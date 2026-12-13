"""YouTube Shorts uploader using YouTube Data API v3 (supports GitHub Secrets JSON env vars)."""

from __future__ import annotations

import os
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def _materialize_secret_file(env_json_key: str, default_path: Path) -> Path:
    """If env_json_key is set (e.g., from GitHub Secrets), write it to a temp path and return it."""
    raw_json = os.getenv(env_json_key)
    if raw_json and raw_json.strip():
        target = Path("/tmp") / default_path.name if os.name != "nt" else Path("output_metadata") / default_path.name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(raw_json.strip(), encoding="utf-8")
        return target
    return default_path


def _get_authenticated_service():
    secrets_file = _materialize_secret_file(
        "YOUTUBE_CLIENT_SECRETS_JSON", Path(os.getenv("YOUTUBE_CLIENT_SECRETS", "client_secrets.json"))
    )
    token_file = _materialize_secret_file(
        "YOUTUBE_TOKEN_JSON", Path(os.getenv("YOUTUBE_TOKEN_FILE", "token.json"))
    )

    creds = Credentials.from_authorized_user_file(str(token_file), SCOPES) if token_file.exists() else None

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
            token_file.write_text(creds.to_json(), encoding="utf-8")
        else:
            if not secrets_file.exists():
                raise FileNotFoundError(
                    "YouTube OAuth token.json / YOUTUBE_TOKEN_JSON is missing or expired without refresh_token."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(secrets_file), SCOPES)
            creds = flow.run_local_server(port=0)
            token_file.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def upload_youtube_short(video_path: Path, title: str, description: str, privacy: str = "public") -> str:
    """Upload a 9:16 MP4 video as a YouTube Short and return its video ID."""
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found for YouTube upload: {video_path}")

    safe_title = title if "#shorts" in title.lower() else f"{title[:90]} #Shorts"
    privacy_status = os.getenv("YOUTUBE_PRIVACY_STATUS", privacy)

    youtube = _get_authenticated_service()
    body = {
        "snippet": {
            "title": safe_title[:100],
            "description": description[:4900],
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    return str(response["id"])
