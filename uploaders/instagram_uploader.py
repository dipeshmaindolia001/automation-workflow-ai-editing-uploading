"""Instagram Reels uploader using Instagram Graph API + Cloudflare Quick Tunnel (Option A).

Temporarily serves the rendered MP4 over a local HTTP server exposed via `cloudflared`,
passes the public HTTPS URL to Meta's Graph API, polls until FINISHED, publishes, and cleans up.
"""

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
def temporary_public_video_url(video_path: Path, timeout_sec: int = 30) -> Iterator[str]:
    """Serve video_path's directory locally and expose it over a temporary Cloudflare HTTPS tunnel."""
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
                "Timed out waiting for Cloudflare Quick Tunnel URL. "
                "Ensure `cloudflared` is installed and on PATH."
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


def upload_instagram_reel(video_path: Path, caption: str) -> str:
    """Publish a 9:16 MP4 as an Instagram Reel and return the published media ID."""
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found for Instagram upload: {video_path}")

    ig_user_id = os.getenv("IG_USER_ID")
    access_token = os.getenv("IG_ACCESS_TOKEN")
    api_version = os.getenv("IG_GRAPH_API_VERSION", "v22.0")

    if not ig_user_id or not access_token:
        raise RuntimeError("IG_USER_ID and IG_ACCESS_TOKEN must be set in .env.")

    base = f"https://graph.facebook.com/{api_version}"

    with temporary_public_video_url(video_path) as public_url:
        create_resp = requests.post(
            f"{base}/{ig_user_id}/media",
            data={
                "media_type": "REELS",
                "video_url": public_url,
                "caption": caption,
                "access_token": access_token,
            },
            timeout=30,
        )
        create_resp.raise_for_status()
        creation_id = create_resp.json()["id"]

        # Poll container status until Meta finishes downloading and processing the video
        for _ in range(30):
            status_resp = requests.get(
                f"{base}/{creation_id}",
                params={"fields": "status_code", "access_token": access_token},
                timeout=15,
            )
            status_resp.raise_for_status()
            status_code = status_resp.json().get("status_code")
            if status_code == "FINISHED":
                break
            if status_code == "ERROR":
                raise RuntimeError(f"Instagram media processing failed: {status_resp.json()}")
            time.sleep(5)
        else:
            raise TimeoutError("Timed out waiting for Instagram media container to finish processing.")

    pub_resp = requests.post(
        f"{base}/{ig_user_id}/media_publish",
        data={"creation_id": creation_id, "access_token": access_token},
        timeout=30,
    )
    pub_resp.raise_for_status()
    return pub_resp.json()["id"]
