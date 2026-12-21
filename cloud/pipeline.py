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
import researcher  # noqa: E402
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
        description="One of: mcq_quiz, image_card, vs_matrix, score_bars, story_scene, timeline, concept_web, split_compare, funnel, stat, bar_chart, checklist",
    )
    metric_label: str = Field(..., description="Short label for chart/stat")
    metric_value: int = Field(..., ge=10, le=100, description="Numeric percentage 10-100")
    question: str | None = Field(default=None, description="Concise tricky question text for mcq_quiz")
    options: list[str] | None = Field(default=None, description="Up to 4 short MCQ options for mcq_quiz (e.g. ['A) ...', 'B) ...', 'C) ...', 'D) ...'])")
    correct_index: int | None = Field(default=None, ge=0, le=3, description="0-based index of the correct option in mcq_quiz")
    reveal_answer: bool = Field(default=False, description="False in opening question beat; True in answer-reveal beat")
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
    script: str = Field(..., description="Natural English + Hinglish (Roman script only, 90-125 words) display script matching exact spoken words")
    tts_script: str = Field(
        ...,
        description="Same English + Hinglish script with phonetic spelling for clear pronunciation: 'J E E', 'neet', 'Aims', 'P Y Q', 'N C E R T', 'N T A', 'Mentschool', 'I I Tians'",
    )
    mood: str = Field(
        default="inspiring",
        description="BGM mood matching script tone: one of emotional, inspiring, focus, energetic, suspense",
    )
    image_queries: list[str] = Field(
        default_factory=list,
        description="2 to 3 clean English photo search queries (e.g., 'Indian engineering student studying desk', 'IIT campus library') for image_card beats",
    )
    visual_beats: list[VisualBeat] = Field(..., description="6 to 8 fast-paced visual scenes (include 1-2 image_card scenes for Story/Viral)")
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
    fallback_models = [primary_model, "gemini-4-hydrogen", "gemini-3.1-flash-lite", "gemini-4-neon", "gemini-4-carbon"]
    unique_models = list(dict.fromkeys(fallback_models))
    models_to_try = unique_models + unique_models
    now_str = datetime.now().strftime("%Y-%m-%d (%B %Y)")
    avoid_list = "\n".join(f"- {t}" for t in recent_topics[:40]) or "- (none)"
    extra = schedule_cfg.get("custom_prompt_extra", "")

    if fixed_topic:
        topic_instruction = f"Use this exact topic: {fixed_topic}"
    elif pillar.lower() in ("concept", "concept & tricks", "tricks"):
        topic_instruction = (
            f"Create a high-engagement TRICKY CONCEPT QUESTION or CONFUSING MCQ CHALLENGE for {exam} ({segment}) aspirants "
            f"(Physics, Chemistry, Maths, or Biology). Pick a classic exam trap where 80%+ students lose marks to negative marking. "
            f"In some videos give 4 short options (A/B/C/D) using an 'mcq_quiz' beat with reveal_answer=false first, "
            f"then explain WHY the trap options are wrong (the exact misconception), and reveal the right option using an 'mcq_quiz' beat "
            f"with reveal_answer=true + explain WHY it is correct in simple English + Hinglish. End with a follow/comment CTA. "
            f"Must be COMPLETELY DIFFERENT from already-used topics."
        )
    else:
        topic_instruction = (
            f"Invent a fresh, high-retention '{pillar}' topic for {exam} ({segment}) aspirants that is COMPLETELY DIFFERENT from the already-used topics below."
        )

    live_research = researcher.gather_research_context(pillar, exam)
    research_block = f"\nLIVE INTERNET RESEARCH (use real student pain points / news when relevant):\n{live_research}\n" if live_research else ""

    prompt = f"""You are the head content creator for Mentskool (mentskool.com).
CURRENT DATE: {now_str}

STANDING RULES (from repo rules.md):
{rules_md}

STYLE & REFERENCES (from repo references.md):
{refs_md}
{research_block}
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
            print(f"[CloudPipeline] Model {m_name} failed ({exc}); sleeping 10s before next fallback...")
            import time

            time.sleep(10)
    assert last_err is not None
    raise last_err


def write_github_status(daily_target: int) -> None:
    """Write live cloud/STATUS.md and GitHub Actions Step Summary from Neon DB."""
    try:
        snap = db.get_dashboard_snapshot(limit=15)
    except Exception as exc:
        print(f"[Status] Could not query Neon snapshot: {exc}")
        return

    today_ok = snap["today_ok"]
    today_pub = snap["today_pub"]
    q_counts = snap["queue_counts"]
    pending = q_counts.get("pending", 0)
    done = q_counts.get("done", 0)
    failed = q_counts.get("failed", 0)
    pct = min(100, int(round((today_ok / max(daily_target, 1)) * 100)))
    bar = "█" * (pct // 10) + "░" * (10 - pct // 10)
    updated_at = datetime.now().strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        "# Mentskool Cloud Automation — Live Status",
        "",
        f"**Last Updated:** `{updated_at}`",
        "",
        f"### Today's Progress: `{today_ok} / {daily_target}` (`{pct}%`) `{bar}`",
        f"- **Published Live Today:** {today_pub}",
        f"- **Neon Queue:** `{pending}` pending · `{done}` done · `{failed}` failed",
        "",
        "### Recent Cloud Runs",
        "| # | Date | Pillar | Exam | Topic | Duration | TTS | YouTube | IG | Status |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in snap["recent_runs"]:
        yt = f"[Watch](https://youtube.com/shorts/{r['youtube_id']})" if r.get("youtube_id") else "—"
        ig = f"`{r['instagram_id']}`" if r.get("instagram_id") else "—"
        dur = f"{r['duration_sec']:.1f}s" if r.get("duration_sec") else "—"
        topic_short = str(r.get("topic") or "")[:55].replace("|", "/")
        lines.append(
            f"| {r['id']} | {r['run_date']} | {r['pillar']} | {r['exam']} | {topic_short} | {dur} | {r.get('tts_engine') or '—'} | {yt} | {ig} | `{r['status']}` |"
        )

    md_text = "\n".join(lines) + "\n"
    (CLOUD_DIR / "STATUS.md").write_text(md_text, encoding="utf-8")

    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        try:
            with open(summary_path, "a", encoding="utf-8") as sf:
                sf.write(md_text)
        except Exception:
            pass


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
    run_id = db.create_video_run(pillar, exam, segment, topic=fixed_topic or f"Researching {pillar} topic...")
    print(f"[CloudPipeline] Run #{run_id} | Generating content | pillar={pillar} exam={exam} segment={segment}")
    try:
        db.update_video_run(run_id, stage="generating_script", stage_detail=f"Researching {pillar} ({exam}) & writing script...")
        content = generate_content(pillar, exam, segment, fixed_topic, recent_topics, schedule_cfg, rules_md, refs_md)
    except Exception as gen_exc:
        db.update_video_run(run_id, stage="failed_script", stage_detail="Script generation failed", status="failed", error=str(gen_exc)[:500])
        write_github_status(daily_target)
        raise

    if topic_row:
        topic_id = int(topic_row["id"])
    else:
        topic_id = db.insert_generated_topic(content.exam, content.segment, pillar, content.topic, source="ai_dynamic")
    db.update_video_run(run_id, topic_id=topic_id, topic=content.topic, stage="downloading_images", stage_detail="Fetching story images & preparing assets...")

    out_dir = CLOUD_DIR / "out"
    work_dir = out_dir / "_work" / slugify(content.topic)
    mp4_path = out_dir / f"{slugify(content.topic)}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"

    yt_id: str | None = None
    ig_id: str | None = None
    tts_engine = "unknown"
    duration = 0.0
    cur_stage = "rendering_video"

    try:
        story_imgs: list[str] = []
        if content.image_queries:
            fetched = researcher.fetch_story_images(content.image_queries, work_dir / "images", max_images=3)
            story_imgs = [str(p) for p in fetched]
            print(f"[CloudPipeline] Downloaded {len(story_imgs)} story images from internet")

        render_payload = content.model_dump()
        render_payload["story_images"] = story_imgs
        render_payload["style"] = "dossier" if pillar.lower() in ("story", "viral") and (today_count % 2 == 1) else "cream"

        db.update_video_run(run_id, stage="rendering_video", stage_detail=f"TTS + Whisper captions + HyperFrames 9:16 ({render_payload['style']})")
        print(f"[CloudPipeline] Rendering 9:16 video ({render_payload['style']}) -> {mp4_path.name}")
        _, tts_engine, duration = render_cloud_video(mp4_path, render_payload, work_dir, schedule_cfg)
        print(f"[CloudPipeline] Rendered {duration:.2f}s via {tts_engine} ({mp4_path.stat().st_size // 1024} KB)")

        if args.dry_run:
            db.mark_topic_done(topic_id, status="pending" if topic_row else "dry_run")
            db.update_video_run(run_id, tts_engine=tts_engine, duration_sec=duration, stage="completed", stage_detail="Dry-run render complete", status="dry_run_ok")
            write_github_status(daily_target)
            print(f"[CloudPipeline] Dry-run complete: {mp4_path}")
            return 0

        upload_errors: list[str] = []
        if schedule_cfg.get("upload_youtube", True):
            cur_stage = "uploading_youtube"
            db.update_video_run(run_id, tts_engine=tts_engine, duration_sec=duration, stage="uploading_youtube", stage_detail="Uploading 9:16 Short to YouTube...")
            try:
                yt_id = upload_youtube_short(
                    mp4_path,
                    content.youtube_title,
                    content.youtube_description,
                    privacy=schedule_cfg.get("youtube_privacy_status", "public"),
                )
                print(f"[CloudPipeline] YouTube uploaded: https://youtube.com/shorts/{yt_id}")
            except Exception as yt_exc:
                upload_errors.append(f"YouTube: {yt_exc}")
                print(f"[CloudPipeline] YouTube upload failed: {yt_exc}")

        if schedule_cfg.get("upload_instagram", True):
            cur_stage = "uploading_instagram"
            db.update_video_run(run_id, youtube_id=yt_id, stage="uploading_instagram", stage_detail="Publishing Reel to Instagram...")
            try:
                ig_id = upload_instagram_reel(mp4_path, content.instagram_caption)
                print(f"[CloudPipeline] Instagram Reel published: media_id={ig_id}")
            except Exception as ig_exc:
                upload_errors.append(f"Instagram: {ig_exc}")
                print(f"[CloudPipeline] Instagram upload failed: {ig_exc}")

        if not yt_id and not ig_id and upload_errors:
            raise RuntimeError(" | ".join(upload_errors))

        err_note = " | ".join(upload_errors)[:500] if upload_errors else None
        final_status = "published" if not upload_errors else "partial_ok"
        db.mark_topic_done(topic_id, youtube_id=yt_id, instagram_id=ig_id, status="done", error=err_note)
        db.update_video_run(
            run_id,
            tts_engine=tts_engine,
            duration_sec=duration,
            youtube_id=yt_id,
            instagram_id=ig_id,
            stage="completed",
            stage_detail="Published!" if not upload_errors else f"Partial: {err_note}",
            status=final_status,
            error=err_note,
        )
        write_github_status(daily_target)
        return 0
    except Exception as exc:
        db.mark_topic_done(topic_id, status="failed", error=str(exc)[:500])
        db.update_video_run(
            run_id,
            tts_engine=tts_engine,
            duration_sec=duration,
            youtube_id=yt_id,
            instagram_id=ig_id,
            stage=f"failed_{cur_stage}",
            stage_detail=f"Failed at {cur_stage}",
            status="failed",
            error=str(exc)[:500],
        )
        write_github_status(daily_target)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
