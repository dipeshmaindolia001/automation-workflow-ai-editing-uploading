"""Neon PostgreSQL persistence layer for the cloud video automation pipeline."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psycopg2
from psycopg2.extras import RealDictCursor


def get_conn():
    """Return a Neon PostgreSQL connection using DATABASE_URL."""
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL environment variable is required for Neon PostgreSQL.")
    return psycopg2.connect(db_url, cursor_factory=RealDictCursor)


def ensure_schema() -> None:
    """Create tables if they do not exist yet."""
    ddl = """
    CREATE TABLE IF NOT EXISTS topics_queue (
        id SERIAL PRIMARY KEY,
        legacy_id INT UNIQUE,
        exam TEXT NOT NULL DEFAULT 'Both',
        segment TEXT NOT NULL DEFAULT '12th+Boards',
        pillar TEXT NOT NULL DEFAULT 'Motivation',
        topic TEXT NOT NULL UNIQUE,
        status TEXT NOT NULL DEFAULT 'pending',
        source TEXT NOT NULL DEFAULT 'queue',
        youtube_id TEXT,
        instagram_id TEXT,
        error TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        completed_at TIMESTAMPTZ
    );

    CREATE TABLE IF NOT EXISTS video_runs (
        id SERIAL PRIMARY KEY,
        run_date DATE NOT NULL DEFAULT CURRENT_DATE,
        topic_id INT REFERENCES topics_queue(id),
        pillar TEXT,
        exam TEXT,
        segment TEXT,
        topic TEXT,
        tts_engine TEXT,
        duration_sec REAL,
        youtube_id TEXT,
        instagram_id TEXT,
        stage TEXT DEFAULT 'queued',
        stage_detail TEXT,
        status TEXT NOT NULL,
        error TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    ALTER TABLE video_runs ADD COLUMN IF NOT EXISTS stage TEXT DEFAULT 'queued';
    ALTER TABLE video_runs ADD COLUMN IF NOT EXISTS stage_detail TEXT;

    CREATE TABLE IF NOT EXISTS app_settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
        conn.commit()


def seed_from_json(json_path: Path) -> int:
    """Idempotently seed topics_queue from a local topics_queue.json file."""
    if not json_path.exists():
        return 0
    items = json.loads(json_path.read_text(encoding="utf-8"))
    inserted = 0
    with get_conn() as conn:
        with conn.cursor() as cur:
            for item in items:
                cur.execute(
                    """
                    INSERT INTO topics_queue (legacy_id, exam, segment, pillar, topic, status, source, completed_at)
                    VALUES (%s, %s, %s, %s, %s, %s, 'queue', %s)
                    ON CONFLICT (topic) DO NOTHING
                    """,
                    (
                        item.get("id"),
                        item.get("exam", "Both"),
                        item.get("segment", "12th+Boards"),
                        item.get("pillar", "Motivation"),
                        item["topic"],
                        item.get("status", "pending"),
                        item.get("completed_at"),
                    ),
                )
                inserted += cur.rowcount
        conn.commit()
    return inserted


def count_today_runs() -> int:
    """Return how many real videos have been uploaded today (excludes dry-runs)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS cnt
                FROM video_runs
                WHERE run_date = CURRENT_DATE AND status IN ('published', 'partial_ok')
                """
            )
            row = cur.fetchone()
            return int(row["cnt"]) if row else 0


def get_recent_topics(limit: int = 120) -> list[str]:
    """Return recent topics from DB so the AI never generates duplicates."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT topic FROM topics_queue ORDER BY id DESC LIMIT %s", (limit,))
            return [r["topic"] for r in cur.fetchall()]


def claim_next_pending_topic() -> dict[str, Any] | None:
    """Atomically claim the next pending topic from topics_queue."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, exam, segment, pillar, topic
                FROM topics_queue
                WHERE status = 'pending'
                ORDER BY id ASC
                LIMIT 1
                FOR UPDATE SKIP LOCKED
                """
            )
            row = cur.fetchone()
            if not row:
                return None
            cur.execute("UPDATE topics_queue SET status = 'running' WHERE id = %s", (row["id"],))
        conn.commit()
        return dict(row)


def insert_generated_topic(exam: str, segment: str, pillar: str, topic: str, source: str = "ai_dynamic") -> int:
    """Insert a newly AI-generated topic as running and return its ID."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO topics_queue (exam, segment, pillar, topic, status, source)
                VALUES (%s, %s, %s, %s, 'running', %s)
                ON CONFLICT (topic) DO UPDATE SET status = 'running'
                RETURNING id
                """,
                (exam, segment, pillar, topic, source),
            )
            row = cur.fetchone()
        conn.commit()
        return int(row["id"])


def mark_topic_done(
    topic_id: int,
    youtube_id: str | None = None,
    instagram_id: str | None = None,
    status: str = "done",
    error: str | None = None,
) -> None:
    """Update topic status after rendering/uploading."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE topics_queue
                SET status = %s,
                    youtube_id = COALESCE(%s, youtube_id),
                    instagram_id = COALESCE(%s, instagram_id),
                    error = %s,
                    completed_at = %s
                WHERE id = %s
                """,
                (status, youtube_id, instagram_id, error, datetime.now(timezone.utc), topic_id),
            )
        conn.commit()


def create_video_run(pillar: str, exam: str, segment: str, topic: str = "Initializing...") -> int:
    """Create a running video_runs row immediately so the web UI can track live stages."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO video_runs (pillar, exam, segment, topic, stage, stage_detail, status)
                VALUES (%s, %s, %s, %s, 'researching', 'Starting cloud pipeline...', 'running')
                RETURNING id
                """,
                (pillar, exam, segment, topic),
            )
            row = cur.fetchone()
        conn.commit()
        return int(row["id"])


def update_video_run(
    run_id: int,
    *,
    topic_id: int | None = None,
    topic: str | None = None,
    stage: str | None = None,
    stage_detail: str | None = None,
    tts_engine: str | None = None,
    duration_sec: float | None = None,
    youtube_id: str | None = None,
    instagram_id: str | None = None,
    status: str | None = None,
    error: str | None = None,
) -> None:
    """Update live stage/progress on an existing video_runs row."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE video_runs
                SET topic_id = COALESCE(%s, topic_id),
                    topic = COALESCE(%s, topic),
                    stage = COALESCE(%s, stage),
                    stage_detail = COALESCE(%s, stage_detail),
                    tts_engine = COALESCE(%s, tts_engine),
                    duration_sec = COALESCE(%s, duration_sec),
                    youtube_id = COALESCE(%s, youtube_id),
                    instagram_id = COALESCE(%s, instagram_id),
                    status = COALESCE(%s, status),
                    error = COALESCE(%s, error)
                WHERE id = %s
                """,
                (topic_id, topic, stage, stage_detail, tts_engine, duration_sec, youtube_id, instagram_id, status, error, run_id),
            )
        conn.commit()


def log_video_run(
    topic_id: int | None,
    pillar: str,
    exam: str,
    segment: str,
    topic: str,
    tts_engine: str,
    duration_sec: float,
    youtube_id: str | None,
    instagram_id: str | None,
    status: str,
    error: str | None = None,
) -> None:
    """Record a pipeline execution in video_runs."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO video_runs (
                    topic_id, pillar, exam, segment, topic,
                    tts_engine, duration_sec, youtube_id, instagram_id, status, error
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    topic_id,
                    pillar,
                    exam,
                    segment,
                    topic,
                    tts_engine,
                    duration_sec,
                    youtube_id,
                    instagram_id,
                    status,
                    error,
                ),
            )
        conn.commit()


def get_setting(key: str, default: str | None = None) -> str | None:
    """Read a key from app_settings."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT value FROM app_settings WHERE key = %s", (key,))
            row = cur.fetchone()
            return str(row["value"]) if row else default


def set_setting(key: str, value: str) -> None:
    """Upsert a key in app_settings."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES (%s, %s, NOW())
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()
                """,
                (key, value),
            )
        conn.commit()


def next_bg_index(total: int) -> int:
    """Rotate background watermark index atomically via Neon app_settings."""
    if total <= 0:
        return 0
    raw = get_setting("bg_rotation_index", "-1")
    idx = (int(raw) + 1) % total
    set_setting("bg_rotation_index", str(idx))
    return idx


def get_dashboard_snapshot(limit: int = 15) -> dict[str, Any]:
    """Return today's progress, queue counts, and recent runs for GitHub STATUS.md."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM video_runs WHERE run_date = CURRENT_DATE AND status IN ('published', 'partial_ok')"
            )
            today_ok = int(cur.fetchone()["cnt"])
            cur.execute(
                "SELECT COUNT(*) AS cnt FROM video_runs WHERE run_date = CURRENT_DATE AND status IN ('published', 'partial_ok')"
            )
            today_pub = int(cur.fetchone()["cnt"])
            cur.execute("SELECT status, COUNT(*) AS cnt FROM topics_queue GROUP BY status")
            q_counts = {r["status"]: int(r["cnt"]) for r in cur.fetchall()}
            cur.execute(
                """
                SELECT id, run_date, pillar, exam, segment, topic, tts_engine,
                       duration_sec, youtube_id, instagram_id, stage, stage_detail, status, error, created_at
                FROM video_runs
                ORDER BY id DESC
                LIMIT %s
                """,
                (limit,),
            )
            recent = [dict(r) for r in cur.fetchall()]
    return {
        "today_ok": today_ok,
        "today_pub": today_pub,
        "queue_counts": q_counts,
        "recent_runs": recent,
    }
