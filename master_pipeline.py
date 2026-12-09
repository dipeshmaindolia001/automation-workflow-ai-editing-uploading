"""Master orchestrator for the MenTool 9:16 video automation pipeline.

Flow:
1. Generate topic, hook, script, YouTube title/description, and IG caption via Gemini API.
2. Render a 1080x1920 (9:16) video using raw assets in D:\\Ai-editing\\raw-videos\\project-7
   and save automatically to D:\\export\\mentool.
3. Upload to YouTube Shorts (Data API v3) and Instagram Reels (Graph API + Cloudflare Quick Tunnel).
"""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from pydantic import BaseModel, Field

from render_video import render_mentool_video
from uploaders.instagram_uploader import upload_instagram_reel
from uploaders.youtube_uploader import upload_youtube_short


class MenToolContent(BaseModel):
    """Structured content payload generated for a single MenTool short."""

    topic: str = Field(..., description="Concise video topic")
    hook: str = Field(..., description="Opening 2-second visual/spoken hook")
    script: str = Field(..., description="Full 30-45 second spoken script")
    youtube_title: str = Field(..., description="YouTube Shorts title (<= 100 chars, includes #Shorts)")
    youtube_description: str = Field(..., description="YouTube Shorts description with hashtags")
    instagram_caption: str = Field(..., description="Instagram Reels caption with CTA and hashtags")


def slugify(text: str) -> str:
    """Convert text into a filesystem-safe slug."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return cleaned[:48] or "mentool-short"


def generate_content(niche_hint: str | None = None) -> MenToolContent:
    """Call Gemini Interactions API to produce structured MenTool video metadata."""
    model = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        raise RuntimeError("GEMINI_API_KEY is missing. Copy .env.example to .env and set your key.")

    client = genai.Client(api_key=api_key)
    topic_instruction = (
        f"Focus on this topic/angle: {niche_hint}."
        if niche_hint
        else "Pick a high-retention, practical topic tailored for MenTool's audience."
    )
    prompt = (
        "You are an expert short-form video strategist for MenTool. "
        f"{topic_instruction} "
        "Generate a punchy 30-45 second vertical video (9:16) script, a strong 2-second hook, "
        "a YouTube Shorts title (under 100 characters, ending with #Shorts), "
        "a YouTube Shorts description, and an engaging Instagram Reels caption."
    )

    interaction = client.interactions.create(
        model=model,
        input=prompt,
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": MenToolContent.model_json_schema(),
        },
    )
    if not interaction.output_text:
        raise RuntimeError("Gemini returned an empty response.")

    return MenToolContent.model_validate_json(interaction.output_text)


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(description="Run the MenTool end-to-end automation pipeline.")
    parser.add_argument("--topic", type=str, default=None, help="Optional topic/angle hint for AI generation")
    parser.add_argument("--generate-only", action="store_true", help="Only generate script/metadata JSON")
    parser.add_argument("--skip-upload", action="store_true", help="Generate and render, but do not upload")
    parser.add_argument("--youtube", action="store_true", help="Upload to YouTube Shorts")
    parser.add_argument("--instagram", action="store_true", help="Upload to Instagram Reels")
    args = parser.parse_args()

    export_dir = Path(os.getenv("EXPORT_MENTOOL_DIR", r"D:\export\mentool"))
    export_dir.mkdir(parents=True, exist_ok=True)

    print("[1/3] Generating MenTool topic, script, and social copy via Gemini...")
    content = generate_content(args.topic)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base_name = f"{stamp}_{slugify(content.topic)}"

    metadata_dir = Path("output_metadata")
    metadata_dir.mkdir(parents=True, exist_ok=True)
    metadata_path = metadata_dir / f"{base_name}.json"
    metadata_path.write_text(content.model_dump_json(indent=2), encoding="utf-8")
    print(f"      Saved metadata -> {metadata_path}")

    if args.generate_only:
        print("Done (--generate-only).")
        return

    print("[2/3] Rendering 9:16 MenTool video...")
    output_video = render_mentool_video(
        output_filename=f"{base_name}.mp4",
        content=content.model_dump(),
    )
    print(f"      Rendered video -> {output_video}")

    if args.skip_upload:
        print("Done (--skip-upload).")
        return

    publish_yt = args.youtube or (not args.youtube and not args.instagram)
    publish_ig = args.instagram or (not args.youtube and not args.instagram)

    if publish_yt:
        print("[3a/3] Uploading to YouTube Shorts...")
        yt_id = upload_youtube_short(
            video_path=output_video,
            title=content.youtube_title,
            description=content.youtube_description,
        )
        print(f"       YouTube Short published: https://youtube.com/shorts/{yt_id}")

    if publish_ig:
        print("[3b/3] Uploading to Instagram Reels (Cloudflare Quick Tunnel)...")
        ig_id = upload_instagram_reel(
            video_path=output_video,
            caption=content.instagram_caption,
        )
        print(f"       Instagram Reel published (media id: {ig_id})")


if __name__ == "__main__":
    main()
