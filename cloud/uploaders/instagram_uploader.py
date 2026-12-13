"""Instagram Reels uploader using Graph API + Cloudflare Quick Tunnel (cross-platform)."""

from __future__ import annotations

import functools
import http.server
import os
import re
import socketserver
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import requests

TRYCLOUDFLARE_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return


@contextmanager
def temporary_public_video_url(video_path: Path, timeout_sec: int = 35) -> Iterator[str]:
    """Serve video_path's directory over HTTP and expose it via a temporary Cloudflare Quick Tunnel."""
    cloudflared_bin = os.getenv("CLOUDFLARED_BIN", "cloudflared")
    handler = functools.partial(_QuietHandler, directory=str(video_path.parent))

    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    server_thread.start()

    tunnel_proc = subprocess.Popen(
        [cloudflared_bin, "tunnel", "--url", f"http://127.0.0.1:{port}", "--no-autoupdate"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    public_base_url: str | None = None
    deadline = time.time() + timeout_sec
    try:
        assert tunnel_proc.stdout is not None
        while time.time() < deadline:
            line = tunnel_proc.stdout.readline()
            if not line:
                if tunnel_proc.poll() is not None:
                    break
                continue
            match = TRYCLOUDFLARE_RE.search(line)
            if match:
                public_base_url = match.group(0)
                break

        if not public_base_url:
            raise RuntimeError(
                "Timed out waiting for Cloudflare Quick Tunnel URL. Ensure `cloudflared` is installed."
            )

        yield f"{public_base_url}/{video_path.name}"
    finally:
        tunnel_proc.terminate()
        try:
            tunnel_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            tunnel_proc.kill()
        httpd.shutdown()
        httpd.server_close()


def _resolve_ig_token() -> str | None:
    """Prefer Neon-stored refreshed token if present, otherwise fall back to IG_ACCESS_TOKEN."""
    try:
        import db

        stored = db.get_setting("ig_access_token")
        if stored:
            return stored
    except Exception:
        pass
    return os.getenv("IG_ACCESS_TOKEN")


def maybe_refresh_ig_token(token: str, api_version: str) -> str:
    """Attempt to refresh a 60-day Instagram long-lived token and persist it in Neon."""
    try:
        resp = requests.get(
            f"https://graph.instagram.com/{api_version}/refresh_access_token",
            params={"grant_type": "ig_refresh_token", "access_token": token},
            timeout=15,
        )
        if resp.ok and resp.json().get("access_token"):
            new_token = resp.json()["access_token"]
            try:
                import db

                db.set_setting("ig_access_token", new_token)
            except Exception:
                pass
            return new_token
    except Exception:
        pass
    return token


def upload_instagram_reel(video_path: Path, caption: str) -> str:
    """Publish a 9:16 MP4 as an Instagram Reel and return the published media ID."""
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found for Instagram upload: {video_path}")

    ig_user_id = os.getenv("IG_USER_ID")
    access_token = _resolve_ig_token()
    api_version = os.getenv("IG_GRAPH_API_VERSION", "v22.0")

    if not ig_user_id or not access_token:
        raise RuntimeError("IG_USER_ID and IG_ACCESS_TOKEN must be set to publish Instagram Reels.")

    access_token = maybe_refresh_ig_token(access_token, api_version)
    base_url = f"https://graph.facebook.com/{api_version}"

    with temporary_public_video_url(video_path) as public_video_url:
        create_resp = requests.post(
            f"{base_url}/{ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": public_video_url,
                "caption": caption[:2200],
                "share_to_feed": "true",
                "access_token": access_token,
            },
            timeout=30,
        )
        if not create_resp.ok:
            raise RuntimeError(f"Instagram /media error {create_resp.status_code}: {create_resp.text}")
        creation_id = create_resp.json()["id"]

        for _ in range(36):
            status_resp = requests.get(
                f"{base_url}/{creation_id}",
                params={"fields": "status_code,status", "access_token": access_token},
                timeout=15,
            )
            status_resp.raise_for_status()
            payload = status_resp.json()
            code = payload.get("status_code")
            if code == "FINISHED":
                break
            if code == "ERROR":
                raise RuntimeError(f"Instagram container processing failed: {payload}")
            time.sleep(5)
        else:
            raise TimeoutError("Instagram media container did not finish processing within 180s.")

        pub_resp = requests.post(
            f"{base_url}/{ig_user_id}/media_publish",
            data={"creation_id": creation_id, "access_token": access_token},
            timeout=30,
        )
        pub_resp.raise_for_status()
        return str(pub_resp.json()["id"])
