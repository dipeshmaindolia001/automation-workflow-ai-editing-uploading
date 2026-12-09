"""Step 2: Autonomous 9:16 vertical video renderer for MenTool (zero raw clips).

1. Synthesizes voiceover WAV via Gemini 3.8 Flash TTS (`gemini-3.8-flash-tts`) using `tts_script`
   so JEE ("jee") and NEET ("neet") are pronounced accurately.
2. Renders a light-theme 1080x1920 explainer video with subtle academic watermark background,
   hook header, animated beat cards, and synchronized captions.
3. Saves the final MP4 automatically to D:\\export\\mentool and runs transcribe.py if present.
"""

from __future__ import annotations

import base64
import os
import subprocess
import textwrap
from pathlib import Path
from typing import Any, Callable

import numpy as np
from google import genai
from moviepy import AudioFileClip, ImageClip, concatenate_videoclips
from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1080, 1920
BG_CREAM = (250, 248, 244)
CARD_WHITE = (255, 255, 255)
INK_DARK = (20, 28, 46)
INK_MUTED = (95, 106, 125)
ACCENT_BLUE = (37, 99, 235)
ACCENT_SOFT = (232, 240, 254)


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"]
        if bold
        else [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"]
    )
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def synthesize_tts_wav(tts_text: str, out_wav: Path) -> Path:
    """Generate WAV voiceover using Gemini 3.8 Flash TTS."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is required for Gemini TTS.")

    voice = os.getenv("GEMINI_TTS_VOICE", "Kore")
    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    interaction = client.interactions.create(
        model="gemini-3.8-flash-tts",
        input=[
            {
                "type": "user_input",
                "content": [
                    {
                        "type": "text",
                        "text": tts_text,
                        "annotations": [
                            {
                                "type": "speech_metadata",
                                "style": "clear, warm, energetic Indian English mentor",
                            }
                        ],
                    }
                ],
            }
        ],
        response_format={"type": "audio"},
        generation_config={"speech_config": [{"voice": voice}]},
    )
    if not interaction.output_audio or not interaction.output_audio.data:
        raise RuntimeError("Gemini TTS returned no audio data.")

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    out_wav.write_bytes(base64.b64decode(interaction.output_audio.data))
    return out_wav


def _find_cached_watermark(ai_editing_dir: Path) -> Image.Image | None:
    bg_dir = ai_editing_dir / "assets" / "mentool" / "backgrounds"
    if not bg_dir.exists():
        return None
    for ext in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
        matches = sorted(bg_dir.glob(ext))
        if matches:
            return Image.open(matches[0]).convert("RGBA")
    return None


def _render_slide_frame(
    exam_tag: str,
    hook: str,
    beat_text: str,
    beat_idx: int,
    total_beats: int,
    watermark: Image.Image | None,
) -> np.ndarray:
    """Render one 1080x1920 light-theme MenTool explainer frame."""
    canvas = Image.new("RGBA", (WIDTH, HEIGHT), (*BG_CREAM, 255))

    if watermark is not None:
        wm = watermark.resize((WIDTH, HEIGHT))
        alpha = wm.getchannel("A").point(lambda p: int(p * 0.10))
        wm.putalpha(alpha)
        canvas = Image.alpha_composite(canvas, wm)

    draw = ImageDraw.Draw(canvas)
    font_pill = _load_font(34, bold=True)
    font_hook = _load_font(56, bold=True)
    font_beat = _load_font(50, bold=False)
    font_footer = _load_font(30, bold=True)

    # Subtle grid lines for academic notebook aesthetic
    for y in range(160, HEIGHT - 160, 120):
        draw.line([(60, y), (WIDTH - 60, y)], fill=(235, 232, 226, 255), width=2)

    # Top brand + exam pill
    draw.rounded_rectangle([80, 110, 560, 185], radius=36, fill=(*ACCENT_SOFT, 255))
    draw.text((112, 127), f"MenTool  •  {exam_tag}", fill=(*ACCENT_BLUE, 255), font=font_pill)

    # Hook headline
    hook_lines = textwrap.wrap(hook, width=28)[:4]
    y_cursor = 240
    for line in hook_lines:
        draw.text((80, y_cursor), line, fill=(*INK_DARK, 255), font=font_hook)
        y_cursor += 74

    # Main explainer card
    card_top = 640
    card_bottom = 1480
    draw.rounded_rectangle(
        [75, card_top, WIDTH - 75, card_bottom],
        radius=36,
        fill=(*CARD_WHITE, 255),
        outline=(218, 224, 235, 255),
        width=4,
    )
    draw.text(
        (120, card_top + 55),
        f"KEY POINT {beat_idx + 1} / {total_beats}",
        fill=(*ACCENT_BLUE, 255),
        font=font_pill,
    )

    beat_lines = textwrap.wrap(beat_text, width=26)[:8]
    by = card_top + 145
    for line in beat_lines:
        draw.text((120, by), line, fill=(*INK_DARK, 255), font=font_beat)
        by += 74

    # Progress bar at bottom
    bar_left, bar_right, bar_y = 80, WIDTH - 80, 1740
    draw.rounded_rectangle([bar_left, bar_y, bar_right, bar_y + 18], radius=9, fill=(225, 229, 236, 255))
    fill_x = bar_left + int((bar_right - bar_left) * ((beat_idx + 1) / max(total_beats, 1)))
    draw.rounded_rectangle([bar_left, bar_y, fill_x, bar_y + 18], radius=9, fill=(*ACCENT_BLUE, 255))
    draw.text((80, 1780), "Save & share with a 2027 aspirant", fill=(*INK_MUTED, 255), font=font_footer)

    return np.array(canvas.convert("RGB"))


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


def render_mentool_video(
    output_filename: str,
    content: dict[str, Any],
    status_cb: Callable[[str, str, str], None] | None = None,
) -> Path:
    """Generate TTS audio, render 9:16 video, and save to D:\\export\\mentool."""
    ai_editing_dir = Path(os.getenv("AI_EDITING_DIR", r"D:\Ai-editing"))
    export_dir = Path(os.getenv("EXPORT_MENTOOL_DIR", r"D:\export\mentool"))
    export_dir.mkdir(parents=True, exist_ok=True)

    output_path = export_dir / output_filename
    wav_path = Path("output_metadata") / f"{Path(output_filename).stem}.wav"

    synthesize_tts_wav(content["tts_script"], wav_path)
    if status_cb:
        status_cb("tts_voiceover", "done", f"Voiceover saved -> {wav_path}")
        status_cb("video_render", "running", "Rendering 1080x1920 MenTool explainer video...")

    beats: list[str] = content.get("visual_beats") or [content.get("script", "")]
    exam_tag = f"{content.get('exam', 'JEE/NEET')} • {content.get('segment', '2027')}"
    watermark = _find_cached_watermark(ai_editing_dir)

    with AudioFileClip(str(wav_path)) as audio_clip:
        per_beat = max(audio_clip.duration / max(len(beats), 1), 1.5)
        slides = [
            ImageClip(
                _render_slide_frame(exam_tag, content["hook"], beat, idx, len(beats), watermark)
            ).with_duration(per_beat)
            for idx, beat in enumerate(beats)
        ]
        video = concatenate_videoclips(slides, method="compose").with_duration(audio_clip.duration)
        video = video.with_audio(audio_clip)
        video.write_videofile(
            str(output_path),
            codec="libx264",
            audio_codec="aac",
            fps=30,
            preset="medium",
            threads=4,
        )

    generate_captions_srt(output_path, ai_editing_dir)
    return output_path
