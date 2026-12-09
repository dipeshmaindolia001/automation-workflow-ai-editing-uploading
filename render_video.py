"""Step 2: 9:16 vertical video renderer for MenTool.

Pulls raw assets from D:\\Ai-editing\\raw-videos\\project-7, composites via MoviePy / FFmpeg
(or HyperFrames / Remotion starters in D:\\Ai-editing\\projects), optionally generates captions
via D:\\Ai-editing\\skills\\transcribe.py, and always writes the final MP4 to D:\\export\\mentool.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from moviepy import VideoFileClip

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm"}


def find_raw_clips(raw_dir: Path) -> list[Path]:
    """Return sorted raw video files inside Raw Project 7."""
    if not raw_dir.exists():
        raise FileNotFoundError(f"Raw assets directory not found: {raw_dir}")
    clips = sorted(p for p in raw_dir.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS)
    if not clips:
        raise FileNotFoundError(f"No raw video files ({', '.join(VIDEO_EXTENSIONS)}) found in {raw_dir}")
    return clips


def ensure_vertical_9x16(clip: VideoFileClip, target_w: int = 1080, target_h: int = 1920) -> VideoFileClip:
    """Center-crop and resize any clip to 1080x1920 (9:16)."""
    target_ratio = target_w / target_h
    current_ratio = clip.w / clip.h

    if current_ratio > target_ratio:
        new_w = int(clip.h * target_ratio)
        x_center = clip.w / 2
        clip = clip.cropped(x1=x_center - new_w / 2, x2=x_center + new_w / 2)
    elif current_ratio < target_ratio:
        new_h = int(clip.w / target_ratio)
        y_center = clip.h / 2
        clip = clip.cropped(y1=y_center - new_h / 2, y2=y_center + new_h / 2)

    return clip.resized((target_w, target_h))


def generate_captions_srt(video_path: Path, ai_editing_dir: Path) -> Path | None:
    """Run the local faster-whisper transcribe.py skill if present."""
    transcribe_script = ai_editing_dir / "skills" / "transcribe.py"
    if not transcribe_script.exists():
        return None

    out_dir = video_path.parent / "_captions"
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["python", str(transcribe_script), str(video_path), "--model", "base", "--out-dir", str(out_dir)],
        check=False,
    )
    srt_path = out_dir / f"{video_path.stem}.srt"
    return srt_path if srt_path.exists() else None


def render_mentool_video(output_filename: str, content: dict[str, Any]) -> Path:
    """Render a 9:16 MenTool video and save it automatically to D:\\export\\mentool."""
    ai_editing_dir = Path(os.getenv("AI_EDITING_DIR", r"D:\Ai-editing"))
    raw_dir = Path(os.getenv("RAW_ASSETS_DIR", r"D:\Ai-editing\raw-videos\project-7"))
    export_dir = Path(os.getenv("EXPORT_MENTOOL_DIR", r"D:\export\mentool"))
    export_dir.mkdir(parents=True, exist_ok=True)

    output_path = export_dir / output_filename
    raw_clips = find_raw_clips(raw_dir)
    source_clip_path = raw_clips[0]

    # Base MoviePy + FFmpeg 9:16 render pipeline (extendable with HyperFrames / Remotion CLI)
    with VideoFileClip(str(source_clip_path)) as clip:
        vertical_clip = ensure_vertical_9x16(clip)
        duration = min(vertical_clip.duration, 45.0)
        trimmed = vertical_clip.subclipped(0, duration)
        trimmed.write_videofile(
            str(output_path),
            codec="libx264",
            audio_codec="aac",
            fps=30,
            preset="medium",
            threads=4,
        )

    # Optionally generate .srt captions using the local transcribe.py skill
    generate_captions_srt(output_path, ai_editing_dir)
    return output_path
