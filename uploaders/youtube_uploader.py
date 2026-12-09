"""YouTube Shorts uploader using YouTube Data API v3 (OAuth 2.0)."""

from __future__ import annotations

import os
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def _get_authenticated_service():
    secrets_file = Path(os.getenv("YOUTUBE_CLIENT_SECRETS", "client_secrets.json"))
    token_file = Path(os.getenv("YOUTUBE_TOKEN_FILE", "token.json"))

    if not secrets_file.exists():
        raise FileNotFoundError(
            f"YouTube OAuth client secrets not found at '{secrets_file}'. "
            "Download it from Google Cloud Console and place it in D:\\Automation Workflow."
        )

    creds = Credentials.from_authorized_user_file(str(token_file), SCOPES) if token_file.exists() else None

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(secrets_file), SCOPES)
            creds = flow.run_local_server(port=0)
        token_file.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def upload_youtube_short(video_path: Path, title: str, description: str) -> str:
    """Upload a 9:16 MP4 video as a YouTube Short and return its video ID."""
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found for YouTube upload: {video_path}")

    safe_title = title if "#shorts" in title.lower() else f"{title[:90]} #Shorts"
    privacy = os.getenv("YOUTUBE_PRIVACY_STATUS", "public")

    youtube = _get_authenticated_service()
    body = {
        "snippet": {
            "title": safe_title[:100],
            "description": description[:4900],
            "categoryId": "22",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        _, response = request.next_chunk()

    return response["id"]
