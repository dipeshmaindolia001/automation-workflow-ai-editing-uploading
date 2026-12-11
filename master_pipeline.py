"""Master orchestrator for the MenTool 9:16 video automation pipeline.

Flow:
1. Pick the next unused topic from topics_queue.json (zero-duplicate) and generate
   script, TTS-normalized script (correct JEE/NEET pronunciation), visual beats,
   YouTube title/description, and IG caption via Gemini API.
2. Generate AI voiceover (Gemini 3.8 Flash TTS) and render a 1080x1920 (9:16)
   light-theme explainer video automatically into D:\\export\\mentool.
3. Upload to YouTube Shorts (Data API v3) and Instagram Reels (Graph API + Cloudflare Quick Tunnel).
"""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from pydantic import BaseModel, Field

from render_video import render_mentool_video
from uploaders.instagram_uploader import upload_instagram_reel
from uploaders.youtube_uploader import upload_youtube_short

QUEUE_FILE = Path("topics_queue.json")
STATUS_FILE = Path("pipeline_status.json")
HISTORY_FILE = Path("output_metadata/topic_history.json")


class VisualBeat(BaseModel):
    """Single fast-paced visual scene for HyperFrames SVG/GSAP motion graphics."""

    headline: str = Field(..., description="Short 3-6 word punchy visual headline")
    subtext: str = Field(..., description="Max 8-10 word supporting line in simple English/Hinglish")
    visual_type: str = Field(
        ...,
        description="One of: vs_matrix, story_scene, timeline, concept_web, split_compare, funnel, stat, bar_chart, checklist",
    )
    metric_label: str = Field(..., description="Short label for chart/stat, e.g., 'High-Yield ROI'")
    metric_value: int = Field(..., ge=10, le=100, description="Numeric percentage 10-100 for animated chart/ring")
    image_idx: int | None = Field(default=None, description="Optional index into story_images for image_card")
    left_title: str | None = Field(default=None, description="Optional left column title for vs_matrix")
    right_title: str | None = Field(default=None, description="Optional right column title for vs_matrix")
    left_points: list[str] | None = Field(default=None, description="Optional left points for vs_matrix")
    right_points: list[str] | None = Field(default=None, description="Optional right points for vs_matrix")
    bars: list[dict[str, Any]] | None = Field(default=None, description="Optional bar items for score_bars")
    left_logo_idx: int | None = Field(default=None, description="Optional left logo index in story_images")
    right_logo_idx: int | None = Field(default=None, description="Optional right logo index in story_images")
    neutral_vs: bool = Field(default=False, description="Use balanced neutral styling for fair brand comparisons")


class MenToolContent(BaseModel):
    """Structured content payload generated for a single Mentskool short."""

    topic: str = Field(..., description="Concise video topic")
    exam: str = Field(..., description="Target exam: JEE, NEET, or Both")
    segment: str = Field(..., description="Target student segment: 11th, 12th+Boards, or Dropper")
    hook: str = Field(..., description="Opening 2-second visual/spoken hook")
    script: str = Field(..., description="Clean Roman-script English/Hinglish display script (uses JEE, NEET, PYQ, IIT, AIIMS)")
    tts_script: str = Field(
        ...,
        description=(
            "Spoken TTS script with phonetic spelling: write 'jee' (single syllable rhyming with see) "
            "instead of 'JEE', 'neet' (rhyming with neat) instead of 'NEET', 'Aims' instead of 'AIIMS', "
            "and 'P Y Q' for 'PYQ'."
        ),
    )
    visual_beats: list[VisualBeat] = Field(
        ...,
        description="6 to 8 fast-paced visual scenes (stat, bar_chart, checklist, comparison) synced across the video",
    )
    youtube_title: str = Field(..., description="YouTube Shorts title (<= 100 chars, includes #Shorts)")
    youtube_description: str = Field(
        ...,
        description=(
            "Rich, SEO-focused YouTube description (~3000-4200 characters) with JEE Main 2027, JEE Advanced 2027, "
            "NEET-UG 2027, Class 11/12/Dropper keywords, Mentskool (mentskool.com) 1:1 IIT/AIIMS mentorship CTA, "
            "and 15-20 targeted hashtags."
        ),
    )
    instagram_caption: str = Field(..., description="Instagram Reels caption with CTA and hashtags")
    story_images: list[str] | None = Field(default=None, description="Optional local image paths for photo story cards")
    bgm_path: str | None = Field(default=None, description="Optional background music audio file path")
    sfx_path: str | None = Field(default=None, description="Optional transition SFX audio file path")


def slugify(text: str) -> str:
    """Convert text into a filesystem-safe slug."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return cleaned[:48] or "mentool-short"


def normalize_for_tts(text: str) -> str:
    """Enforce exact spoken pronunciation for JEE, NEET, Mentskool, IITians, and exam acronyms."""
    replacements = [
        (r"\bMentskool\b", "Mentschool"),
        (r"\bIITians\b", "I I Tians"),
        (r"\bIITian\b", "I I Tian"),
        (r"\bJEE\b", "jee"),
        (r"\bNEET\b", "neet"),
        (r"\bAIIMS\b", "Aims"),
        (r"\bPYQs\b", "P Y Qs"),
        (r"\bPYQ\b", "P Y Q"),
        (r"\bNTA\b", "N T A"),
        (r"\bIITs\b", "I I Ts"),
        (r"\bIIT\b", "I I T"),
        (r"\bMBBS\b", "M B B S"),
    ]
    out = text
    for pattern, repl in replacements:
        out = re.sub(pattern, repl, out)
    return out


def update_pipeline_status(
    stage: str,
    state: str,
    topic: str = "",
    detail: str = "",
    output_video: str = "",
) -> None:
    """Persist live CI/CD stage status for dashboard.py."""
    stages = [
        "topic_and_script",
        "tts_voiceover",
        "video_render",
        "youtube_upload",
        "instagram_upload",
    ]
    current_data: dict[str, Any] = {}
    if STATUS_FILE.exists():
        try:
            current_data = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            current_data = {}

    stage_map = current_data.get("stages") or {s: "pending" for s in stages}
    if stage in stage_map:
        stage_map[stage] = state

    payload = {
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "current_stage": stage,
        "overall_state": state if stage == "completed" or state == "failed" else "running",
        "topic": topic or current_data.get("topic", ""),
        "detail": detail,
        "output_video": output_video or current_data.get("output_video", ""),
        "stages": stage_map,
    }
    STATUS_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def reset_pipeline_status(topic: str) -> None:
    """Initialize fresh CI/CD pipeline run status."""
    STATUS_FILE.write_text(
        json.dumps(
            {
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "current_stage": "topic_and_script",
                "overall_state": "running",
                "topic": topic,
                "detail": "Starting pipeline...",
                "output_video": "",
                "stages": {
                    "topic_and_script": "running",
                    "tts_voiceover": "pending",
                    "video_render": "pending",
                    "youtube_upload": "pending",
                    "instagram_upload": "pending",
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def pop_next_queued_topic() -> dict[str, Any] | None:
    """Return the next pending topic from topics_queue.json without repeating past topics."""
    if not QUEUE_FILE.exists():
        return None
    queue = json.loads(QUEUE_FILE.read_text(encoding="utf-8"))
    for item in queue:
        if item.get("status") == "pending":
            return item
    return None


def mark_topic_done(topic_id: int | None, topic_text: str) -> None:
    """Mark topic as done in topics_queue.json and append to topic_history.json."""
    if topic_id is not None and QUEUE_FILE.exists():
        queue = json.loads(QUEUE_FILE.read_text(encoding="utf-8"))
        for item in queue:
            if item.get("id") == topic_id:
                item["status"] = "done"
                item["completed_at"] = datetime.now().isoformat(timespec="seconds")
                break
        QUEUE_FILE.write_text(json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8")

    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    history: list[dict[str, str]] = []
    if HISTORY_FILE.exists():
        history = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    history.append({"topic": topic_text, "timestamp": datetime.now().isoformat(timespec="seconds")})
    HISTORY_FILE.write_text(json.dumps(history, indent=2, ensure_ascii=False), encoding="utf-8")


def generate_content(topic_entry: dict[str, Any] | None, custom_topic: str | None = None) -> MenToolContent:
    """Call Gemini Interactions API to produce structured MenTool video metadata."""
    model = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        raise RuntimeError("GEMINI_API_KEY is missing. Copy .env.example to .env and set your key.")

    client = genai.Client(api_key=api_key, http_options={"timeout": 60000})
    if custom_topic:
        topic_instruction = f"Topic: {custom_topic}."
    elif topic_entry:
        topic_instruction = (
            f"Topic: {topic_entry['topic']}\n"
            f"Exam: {topic_entry['exam']} (2027/2028 aspirants)\n"
            f"Student Segment: {topic_entry['segment']}\n"
            f"Pillar: {topic_entry['pillar']}"
        )
    else:
        topic_instruction = "Pick an original, high-retention JEE or NEET 2027/2028 aspirant topic."

    today_str = datetime.now().strftime("%B %d, %Y")
    prompt = (
        "You are an expert short-form video strategist for Mentskool (mentskool.com), a 1:1 mentorship "
        "platform connecting JEE (Main & Advanced) and NEET-UG aspirants with verified IIT & AIIMS mentors.\n"
        f"CURRENT DATE: {today_str} (IMPORTANT: Keep all timelines, exam countdowns, and advice accurate to {today_str}—do NOT reference past months like October as upcoming).\n"
        f"{topic_instruction}\n\n"
        "Requirements:\n"
        "- Generate a high-energy, fast-paced 35-45 second vertical video (9:16) script mixing simple everyday English and "
        "natural Hinglish in Roman script (NEVER Urdu/Arabic/Devanagari). Use easy words—NO AI buzzwords or tough vocabulary.\n"
        "- Value-first: educate, clarify doubts, or share practical strategy for Class 11, Class 12+Boards, or Droppers.\n"
        "- In `script`, write JEE, NEET, PYQ, IIT, AIIMS normally for on-screen captions.\n"
        "- In `tts_script`, write phonetic spelling so TTS pronounces them right: "
        "'jee' (single syllable rhyming with see, NOT J-E-E) for JEE, 'neet' (rhyming with neat) for NEET, "
        "'Mentschool' for Mentskool, 'I I Tians' for IITians, 'Aims' for AIIMS, and 'P Y Q' for PYQ.\n"
        "- Provide 6 to 8 fast-paced `visual_beats` mixing `story_scene`, `timeline`, `concept_web`, `split_compare`, `funnel`, `stat`, `bar_chart`, and `checklist` so every 3-4 seconds shows a fresh explanation animation.\n"
        "- `youtube_title` must be <= 100 chars and include #Shorts.\n"
        "- `youtube_description` must be ~3000-4200 characters (under YouTube's 5000 char limit), SEO-packed with JEE/NEET 2027 keywords, actionable summary, Mentskool (mentskool.com) 1:1 IIT/AIIMS mentorship info, and hashtags."
    )

    preferred = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    fallback_models = list(dict.fromkeys([preferred, "gemini-4-carbon", "gemini-4-hydrogen"]))
    interaction = None
    last_err: Exception | None = None
    for candidate_model in fallback_models:
        try:
            interaction = client.interactions.create(
                model=candidate_model,
                input=prompt,
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": MenToolContent.model_json_schema(),
                },
            )
            break
        except Exception as exc:
            last_err = exc
            print(f"      Model {candidate_model} unavailable ({exc}); trying fallback...")
    if interaction is None:
        raise RuntimeError(f"All Gemini models failed: {last_err}")
    if not interaction.output_text:
        raise RuntimeError("Gemini returned an empty response.")

    content = MenToolContent.model_validate_json(interaction.output_text)
    content.tts_script = normalize_for_tts(content.tts_script)
    return content


def main() -> None:
    load_dotenv()

    parser = argparse.ArgumentParser(description="Run the MenTool end-to-end automation pipeline.")
    parser.add_argument("--topic", type=str, default=None, help="Optional custom topic override")
    parser.add_argument("--style", type=str, default="default", choices=["default", "dossier"], help="Visual style")
    parser.add_argument("--re-render", type=str, default=None, help="Re-render an existing metadata JSON file")
    parser.add_argument("--generate-only", action="store_true", help="Only generate script/metadata JSON")
    parser.add_argument("--skip-upload", action="store_true", help="Generate and render, but do not upload")
    parser.add_argument("--youtube", action="store_true", help="Upload to YouTube Shorts")
    parser.add_argument("--instagram", action="store_true", help="Upload to Instagram Reels")
    args = parser.parse_args()

    export_dir = Path(os.getenv("EXPORT_MENTOOL_DIR", r"D:\export\mentool"))
    export_dir.mkdir(parents=True, exist_ok=True)

    if args.re_render:
        metadata_path = Path(args.re_render)
        raw_text = metadata_path.read_text(encoding="utf-8").replace("MenTool", "Mentskool")
        metadata_path.write_text(raw_text, encoding="utf-8")
        content = MenToolContent.model_validate_json(raw_text)
        base_name = metadata_path.stem
        reset_pipeline_status(content.topic)
        update_pipeline_status("topic_and_script", "done", topic=content.topic, detail=f"Loaded {metadata_path}")
    else:
        topic_entry = None if args.topic else pop_next_queued_topic()
        display_topic = args.topic or (topic_entry["topic"] if topic_entry else "Custom Mentskool Topic")
        reset_pipeline_status(display_topic)

    try:
        if not args.re_render:
            print(f"[1/3] Generating Mentskool script & copy via Gemini...\n      Topic: {display_topic}")
            content = generate_content(topic_entry, args.topic)

            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            base_name = f"{stamp}_{slugify(content.topic)}"

            metadata_dir = Path("output_metadata")
            metadata_dir.mkdir(parents=True, exist_ok=True)
            metadata_path = metadata_dir / f"{base_name}.json"
            metadata_path.write_text(content.model_dump_json(indent=2), encoding="utf-8")
            mark_topic_done(topic_entry["id"] if topic_entry else None, content.topic)
            update_pipeline_status("topic_and_script", "done", topic=content.topic, detail=f"Saved {metadata_path}")
            print(f"      Saved metadata -> {metadata_path}")

            if args.generate_only:
                update_pipeline_status("completed", "done", detail="Completed (--generate-only)")
                print("Done (--generate-only).")
                return

        print("[2/3] Generating Gemini TTS voiceover & rendering 9:16 Mentskool video...")
        update_pipeline_status("tts_voiceover", "running", detail="Synthesizing Gemini 3.8 TTS voiceover...")
        render_payload = content.model_dump()
        render_payload["style"] = args.style
        output_video = render_mentool_video(
            output_filename=f"{base_name}.mp4",
            content=render_payload,
            status_cb=lambda stg, st, msg: update_pipeline_status(stg, st, detail=msg),
        )
        update_pipeline_status(
            "video_render",
            "done",
            detail=f"Rendered to {output_video}",
            output_video=str(output_video),
        )
        print(f"      Rendered video -> {output_video}")

        if args.skip_upload:
            update_pipeline_status("completed", "done", detail="Completed (--skip-upload)")
            print("Done (--skip-upload).")
            return

        publish_yt = args.youtube or (not args.youtube and not args.instagram)
        publish_ig = args.instagram or (not args.youtube and not args.instagram)

        if publish_yt:
            update_pipeline_status("youtube_upload", "running", detail="Uploading to YouTube Shorts...")
            print("[3a/3] Uploading to YouTube Shorts...")
            yt_id = upload_youtube_short(
                video_path=output_video,
                title=content.youtube_title,
                description=content.youtube_description,
            )
            update_pipeline_status("youtube_upload", "done", detail=f"https://youtube.com/shorts/{yt_id}")
            print(f"       YouTube Short published: https://youtube.com/shorts/{yt_id}")
        else:
            update_pipeline_status("youtube_upload", "skipped", detail="Skipped")

        if publish_ig:
            update_pipeline_status("instagram_upload", "running", detail="Uploading to Instagram Reels...")
            print("[3b/3] Uploading to Instagram Reels (Cloudflare Quick Tunnel)...")
            ig_id = upload_instagram_reel(
                video_path=output_video,
                caption=content.instagram_caption,
            )
            update_pipeline_status("instagram_upload", "done", detail=f"Media ID: {ig_id}")
            print(f"       Instagram Reel published (media id: {ig_id})")
        else:
            update_pipeline_status("instagram_upload", "skipped", detail="Skipped")

        update_pipeline_status("completed", "done", detail="Pipeline finished successfully.")
    except Exception as exc:
        update_pipeline_status("failed", "failed", detail=str(exc))
        raise


if __name__ == "__main__":
    main()
