"""Cloud master orchestrator for Mentskool 9:16 automated video generation & publishing.

Reads dynamic config from:
- cloud/config/schedule.json (daily target, content mix, TTS mode, upload toggles)
- cloud/config/rules.md (brand, language, TTS phonetic, caption, visual rules)
- cloud/config/references.md (style references & hook notes)
State & queue are persisted in Neon PostgreSQL (DATABASE_URL).
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from pydantic import BaseModel, Field

CLOUD_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(CLOUD_DIR))

import db  # noqa: E402
from renderer import render_cloud_video  # noqa: E402
from uploaders.instagram_uploader import upload_instagram_reel  # noqa: E402
from uploaders.youtube_uploader import upload_youtube_short  # noqa: E402

CONFIG_DIR = CLOUD_DIR / "config"


class BarItem(BaseModel):
    name: str
    pct: int = Field(..., ge=0, le=100)


class VisualBeat(BaseModel):
    headline: str = Field(..., description="Short 3-6 word punchy visual headline")
    subtext: str = Field(..., description="Max 8-10 word supporting line in simple English/Hinglish")
    visual_type: str = Field(
        ...,
        description="One of: vs_matrix, score_bars, story_scene, timeline, concept_web, split_compare, funnel, stat, bar_chart, checklist",
    )
    metric_label: str = Field(..., description="Short label for chart/stat")
    metric_value: int = Field(..., ge=10, le=100, description="Numeric percentage 10-100")
    left_title: str | None = None
    right_title: str | None = None
    left_points: list[str] | None = None
    right_points: list[str] | None = None
    bars: list[BarItem] | None = None
    neutral_vs: bool = False


class CloudVideoContent(BaseModel):
    topic: str = Field(..., description="Concise, unique video topic")
    exam: str = Field(..., description="Target exam: JEE, NEET, or Both")
    segment: str = Field(..., description="Target student segment: 11th, 12th+Boards, or Dropper")
    hook: str = Field(..., description="Opening 2-second visual/spoken hook")
    script: str = Field(..., description="Clean Roman-script English/Hinglish display script (90-125 words)")
    tts_script: str = Field(
        ...,
        description="Spoken TTS script with phonetic spelling: 'jee', 'neet', 'Aims', 'P Y Q', 'Mentschool', 'I I Tians'",
    )
    visual_beats: list[VisualBeat] = Field(..., description="6 to 8 fast-paced visual scenes")
    youtube_title: str = Field(..., description="YouTube Shorts title (<= 100 chars, includes #Shorts)")
    youtube_description: str = Field(..., description="Rich SEO YouTube description (~3000-4200 chars) + hashtags")
    instagram_caption: str = Field(..., description="Instagram Reels caption with CTA and hashtags")


def load_configs() -> tuple[dict[str, Any], str, str]:
    schedule_cfg = json.loads((CONFIG_DIR / "schedule.json").read_text(encoding="utf-8"))
    rules_md = (CONFIG_DIR / "rules.md").read_text(encoding="utf-8")
    refs_md = (CONFIG_DIR / "references.md").read_text(encoding="utf-8")
    return schedule_cfg, rules_md, refs_md


def generate_content(
    pillar: str,
    exam: str,
    segment: str,
    fixed_topic: str | None,
    recent_topics: list[str],
    schedule_cfg: dict[str, Any],
    rules_md: str,
    refs_md: str,
) -> CloudVideoContent:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is required.")

    client = genai.Client(api_key=api_key)
    primary_model = os.getenv("GEMINI_MODEL", schedule_cfg.get("gemini_model", "gemini-3.5-flash-lite"))
    fallback_models = [primary_model, "gemini-4-hydrogen", "gemini-3.1-flash-lite"]
    # Deduplicate while preserving order
    models_to_try = list(dict.fromkeys(fallback_models))
    now_str = datetime.now().strftime("%Y-%m-%d (%B %Y)")
    avoid_list = "\n".join(f"- {t}" for t in recent_topics[:40]) or "- (none)"
    extra = schedule_cfg.get("custom_prompt_extra", "")

    topic_instruction = (
        f"Use this exact topic: {fixed_topic}"
        if fixed_topic
        else f"Invent a fresh, high-retention '{pillar}' topic for {exam} ({segment}) aspirants that is COMPLETELY DIFFERENT from the already-used topics below."
    )

    prompt = f"""You are the head content creator for Mentskool (mentskool.com).
CURRENT DATE: {now_str}

STANDING RULES (from repo rules.md):
{rules_md}

STYLE & REFERENCES (from repo references.md):
{refs_md}

TASK:
- Pillar: {pillar}
- Target Exam: {exam}
- Student Segment: {segment}
- {topic_instruction}
{f"- Extra directive: {extra}" if extra else ""}

ALREADY USED TOPICS (DO NOT REPEAT OR PARAPHRASE):
{avoid_list}

Return valid JSON matching the CloudVideoContent schema.
"""
    last_err: Exception | None = None
    for m_name in models_to_try:
        try:
            resp = client.models.generate_content(
                model=m_name,
                contents=prompt,
                config={
                    "response_mime_type": "application/json",
                    "response_schema": CloudVideoContent,
                    "temperature": 0.7,
                },
            )
            return CloudVideoContent.model_validate_json(resp.text)
        except Exception as exc:
            last_err = exc
            print(f"[CloudPipeline] Model {m_name} failed ({exc}); trying next fallback...")
    assert last_err is not None
    raise last_err


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:48] or "mentskool_short"


def main() -> int:
    load_dotenv(CLOUD_DIR.parent / ".env")
    parser = argparse.ArgumentParser(description="Mentskool Cloud Automated Video Pipeline")
    parser.add_argument("--dry-run", action="store_true", help="Generate & render MP4 without uploading")
    parser.add_argument("--force", action="store_true", help="Ignore daily_target quota check")
    parser.add_argument("--pillar", type=str, default="", help="Override pillar (Motivation/Story/Viral/Queue/Custom)")
    parser.add_argument("--topic", type=str, default="", help="Override exact topic")
    parser.add_argument("--exam", type=str, default="", help="Override exam (JEE/NEET/Both)")
    parser.add_argument("--segment", type=str, default="", help="Override segment (11th/12th+Boards/Dropper)")
    args = parser.parse_args()

    schedule_cfg, rules_md, refs_md = load_configs()
    if not schedule_cfg.get("enabled", True) and not args.force:
        print("[CloudPipeline] Disabled in cloud/config/schedule.json. Exiting cleanly.")
        return 0

    db.ensure_schema()
    today_count = db.count_today_runs()
    hard_cap = int(schedule_cfg.get("youtube_daily_hard_cap", 6))
    daily_target = min(int(schedule_cfg.get("daily_target", 5)), hard_cap)

    if today_count >= daily_target and not args.force:
        print(f"[CloudPipeline] Daily target reached ({today_count}/{daily_target}). Exiting cleanly.")
        return 0

    mix = schedule_cfg.get("content_mix") or ["Queue", "Motivation", "Viral", "Story"]
    pillar = args.pillar.strip() or mix[today_count % len(mix)]
    exam = args.exam.strip() or random.choice(schedule_cfg.get("default_exams", ["JEE", "NEET", "Both"]))
    segment = args.segment.strip() or random.choice(schedule_cfg.get("default_segments", ["11th", "12th+Boards", "Dropper"]))

    topic_row: dict[str, Any] | None = None
    fixed_topic: str | None = args.topic.strip() or None
    if not fixed_topic and pillar.lower() == "queue":
        topic_row = db.claim_next_pending_topic()
        if topic_row:
            fixed_topic = topic_row["topic"]
            exam = topic_row["exam"]
            segment = topic_row["segment"]
            pillar = topic_row["pillar"]
        else:
            pillar = "Motivation"

    recent_topics = db.get_recent_topics(120)
    print(f"[CloudPipeline] Generating content | pillar={pillar} exam={exam} segment={segment}")
    content = generate_content(pillar, exam, segment, fixed_topic, recent_topics, schedule_cfg, rules_md, refs_md)

    if topic_row:
        topic_id = int(topic_row["id"])
    else:
        topic_id = db.insert_generated_topic(content.exam, content.segment, pillar, content.topic, source="ai_dynamic")

    out_dir = CLOUD_DIR / "out"
    work_dir = out_dir / "_work" / slugify(content.topic)
    mp4_path = out_dir / f"{slugify(content.topic)}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"

    yt_id: str | None = None
    ig_id: str | None = None
    tts_engine = "unknown"
    duration = 0.0

    try:
        print(f"[CloudPipeline] Rendering 9:16 video -> {mp4_path.name}")
        _, tts_engine, duration = render_cloud_video(mp4_path, content.model_dump(), work_dir, schedule_cfg)
        print(f"[CloudPipeline] Rendered {duration:.2f}s via {tts_engine} ({mp4_path.stat().st_size // 1024} KB)")

        if args.dry_run:
            db.mark_topic_done(topic_id, status="pending" if topic_row else "dry_run")
            db.log_video_run(topic_id, pillar, content.exam, content.segment, content.topic, tts_engine, duration, None, None, "dry_run_ok")
            print(f"[CloudPipeline] Dry-run complete: {mp4_path}")
            return 0

        if schedule_cfg.get("upload_youtube", True):
            yt_id = upload_youtube_short(
                mp4_path,
                content.youtube_title,
                content.youtube_description,
                privacy=schedule_cfg.get("youtube_privacy_status", "public"),
            )
            print(f"[CloudPipeline] YouTube uploaded: https://youtube.com/shorts/{yt_id}")

        if schedule_cfg.get("upload_instagram", True):
            ig_id = upload_instagram_reel(mp4_path, content.instagram_caption)
            print(f"[CloudPipeline] Instagram Reel published: media_id={ig_id}")

        db.mark_topic_done(topic_id, youtube_id=yt_id, instagram_id=ig_id, status="done")
        db.log_video_run(topic_id, pillar, content.exam, content.segment, content.topic, tts_engine, duration, yt_id, ig_id, "published")
        return 0
    except Exception as exc:
        db.mark_topic_done(topic_id, status="failed", error=str(exc)[:500])
        db.log_video_run(topic_id, pillar, content.exam, content.segment, content.topic, tts_engine, duration, yt_id, ig_id, "failed", error=str(exc)[:500])
        raise


if __name__ == "__main__":
    raise SystemExit(main())
