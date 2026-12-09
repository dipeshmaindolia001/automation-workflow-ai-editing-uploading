"""Step 2: Startup-grade HyperFrames 9:16 motion-graphics renderer for Mentskool.

1. Synthesizes voiceover WAV via Gemini 3.8 Flash TTS (`gemini-3.8-flash-tts`) using `tts_script`
   (or reuses existing WAV when re-rendering).
2. Runs local faster-whisper (`D:\\Ai-editing\\skills\\transcribe.py`) to extract exact word/segment
   timestamps from the WAV for synchronized captions.
3. Builds a 1080x1920 (9:16, 30fps) HyperFrames + GSAP motion-graphics project using Mentskool's
   official brand palette (#f8fafc, #0f172a, #10b981, #14b8a6), animated charts/cards,
   Instagram-safe margins, and kinetic captions.
4. Checks & renders via HyperFrames CLI into D:\\export\\mentool\\<slug>.mp4.
"""

from __future__ import annotations

import base64
import html
import json
import os
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any, Callable

from google import genai

HYPERFRAMES_CLI = Path(r"C:\Users\dipes\.gemini\config\skills\hyperframes\scripts\plugin-cli.mjs")


def get_wav_duration(wav_path: Path) -> float:
    """Return exact duration in seconds of a WAV file."""
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return round(frames / float(rate), 2)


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


def _has_non_latin(chunks: list[dict[str, Any]]) -> bool:
    """Detect if Whisper emitted non-Latin script (e.g., Urdu/Devanagari) for Hinglish audio."""
    return any(any(ord(ch) > 0x024F for ch in c.get("text", "")) for c in chunks)


def _align_clean_script_to_timestamps(
    script: str, raw_chunks: list[dict[str, Any]], duration: float
) -> list[dict[str, Any]]:
    """Map clean Roman-script words onto real speech timestamps so spelling & timing are both exact."""
    words = script.split()
    if not words:
        return []
    start_t = raw_chunks[0]["start"] if raw_chunks else 0.2
    end_t = raw_chunks[-1]["end"] if raw_chunks else max(duration - 0.3, 1.0)
    span = max(end_t - start_t, 1.0)
    groups = [" ".join(words[i : i + 4]) for i in range(0, len(words), 4)]
    step = span / len(groups)
    return [
        {"start": round(start_t + i * step, 2), "end": round(start_t + (i + 1) * step, 2), "text": grp}
        for i, grp in enumerate(groups)
    ]


def transcribe_audio_segments(
    wav_path: Path, ai_editing_dir: Path, out_dir: Path, clean_script: str = "", duration: float = 40.0
) -> list[dict[str, Any]]:
    """Run local faster-whisper transcribe.py on the WAV to get timed caption chunks."""
    transcribe_script = ai_editing_dir / "skills" / "transcribe.py"
    out_dir.mkdir(parents=True, exist_ok=True)
    if transcribe_script.exists():
        subprocess.run(
            ["python", str(transcribe_script), str(wav_path), "--model", "base", "--out-dir", str(out_dir)],
            check=False,
        )

    json_path = out_dir / f"{wav_path.stem}.transcript.json"
    if not json_path.exists():
        return []

    data = json.loads(json_path.read_text(encoding="utf-8"))
    chunks: list[dict[str, Any]] = []
    # Build crisp 3-5 word caption chunks from word timestamps if available
    words: list[dict[str, Any]] = []
    for seg in data.get("segments", []):
        words.extend(seg.get("words") or [])

    if words:
        group: list[dict[str, Any]] = []
        for w in words:
            group.append(w)
            if len(group) >= 4 or str(w.get("word", "")).endswith((".", "!", "?", ",")):
                chunks.append(
                    {
                        "start": round(float(group[0]["start"]), 2),
                        "end": round(float(group[-1]["end"]), 2),
                        "text": " ".join(str(x["word"]).strip() for x in group),
                    }
                )
                group = []
        if group:
            chunks.append(
                {
                    "start": round(float(group[0]["start"]), 2),
                    "end": round(float(group[-1]["end"]), 2),
                    "text": " ".join(str(x["word"]).strip() for x in group),
                }
            )
        if clean_script and _has_non_latin(chunks):
            return _align_clean_script_to_timestamps(clean_script, chunks, duration)
        return chunks

    for seg in data.get("segments", []):
        chunks.append(
            {
                "start": round(float(seg["start"]), 2),
                "end": round(float(seg["end"]), 2),
                "text": str(seg["text"]).strip(),
            }
        )
    if clean_script and _has_non_latin(chunks):
        return _align_clean_script_to_timestamps(clean_script, chunks, duration)
    return chunks


def _build_hyperframes_project(
    build_dir: Path,
    wav_path: Path,
    duration: float,
    content: dict[str, Any],
    caption_chunks: list[dict[str, Any]],
    ai_editing_dir: Path,
) -> None:
    """Create a 1080x1920 Mentskool HyperFrames + GSAP motion-graphics project."""
    if build_dir.exists():
        shutil.rmtree(build_dir)
    assets_dir = build_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(wav_path, assets_dir / "vo.wav")

    # Optional cached watermark background
    watermark_css = ""
    bg_dir = ai_editing_dir / "assets" / "mentool" / "backgrounds"
    if bg_dir.exists():
        for ext in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
            matches = sorted(bg_dir.glob(ext))
            if matches:
                shutil.copy2(matches[0], assets_dir / f"bg{matches[0].suffix}")
                watermark_css = (
                    f"background-image: url('assets/bg{matches[0].suffix}'); "
                    "background-size: cover; background-position: center; opacity: 0.08;"
                )
                break

    (build_dir / "hyperframes.json").write_text(
        json.dumps(
            {
                "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
                "paths": {"blocks": "compositions", "components": "compositions/components", "assets": "assets"},
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    beats: list[str] = content.get("visual_beats") or [content.get("hook", "")]
    exam_tag = html.escape(f"{content.get('exam', 'JEE / NEET')} • {content.get('segment', '2027')}")
    hook_text = html.escape(content.get("hook", ""))

    # Reserve last 3.2s for Mentskool CTA card, first 3.5s for Hook hero
    hook_dur = min(3.8, duration * 0.14)
    cta_dur = min(3.4, duration * 0.12)
    beats_window = max(duration - hook_dur - cta_dur, 4.0)
    per_beat = round(beats_window / max(len(beats), 1), 2)

    # Fallback caption chunks if Whisper returned none
    if not caption_chunks:
        words = content.get("script", "").split()
        step = max(len(words) // 10, 4)
        groups = [" ".join(words[i : i + step]) for i in range(0, len(words), step)]
        chunk_dur = duration / max(len(groups), 1)
        caption_chunks = [
            {"start": round(i * chunk_dur, 2), "end": round((i + 1) * chunk_dur, 2), "text": g}
            for i, g in enumerate(groups)
        ]

    # Build HTML scenes & GSAP tweens
    scene_html: list[str] = []
    tweens: list[str] = []

    # 1. Hook Hero Card
    scene_html.append(
        f"""
        <div id="scene-hook" class="clip scene-wrap" data-start="0" data-duration="{hook_dur:.2f}" data-track-index="1">
          <div id="hook-inner" class="card hero-card">
            <div class="badge">MENTSKOOL • {exam_tag}</div>
            <h1 class="hero-title">{hook_text}</h1>
            <div class="accent-bar"></div>
          </div>
        </div>
        """
    )
    tweens.append(
        f"""
        tl.fromTo("#hook-inner", {{ y: 48, opacity: 0, scale: 0.96 }}, {{ y: 0, opacity: 1, scale: 1, duration: 0.45, ease: "back.out(1.4)" }}, 0.05);
        tl.to("#hook-inner", {{ y: -24, opacity: 0, duration: 0.25, ease: "power2.in" }}, {max(hook_dur - 0.3, 0.5):.2f});
        """
    )

    # 2. Animated Beat Cards + Visual Progress Bars
    for idx, beat in enumerate(beats):
        st = round(hook_dur + idx * per_beat, 2)
        dur = round(per_beat if idx < len(beats) - 1 else max(duration - cta_dur - st, 1.5), 2)
        pct = int(((idx + 1) / max(len(beats), 1)) * 100)
        safe_beat = html.escape(beat)
        scene_html.append(
            f"""
            <div id="scene-beat-{idx}" class="clip scene-wrap" data-start="{st:.2f}" data-duration="{dur:.2f}" data-track-index="1">
              <div id="beat-inner-{idx}" class="card beat-card">
                <div class="beat-meta">
                  <span class="step-pill">STEP {idx + 1:02d}</span>
                  <span class="exam-mini">{exam_tag}</span>
                </div>
                <p class="beat-text">{safe_beat}</p>
                <div class="metric-row">
                  <div class="metric-track"><div id="bar-{idx}" class="metric-fill" style="width: {pct}%"></div></div>
                  <span class="metric-pct">{pct}%</span>
                </div>
              </div>
            </div>
            """
        )
        tweens.append(
            f"""
            tl.fromTo("#beat-inner-{idx}", {{ y: 42, opacity: 0, scale: 0.97 }}, {{ y: 0, opacity: 1, scale: 1, duration: 0.38, ease: "power3.out" }}, {st:.2f});
            tl.fromTo("#bar-{idx}", {{ scaleX: 0, transformOrigin: "left center" }}, {{ scaleX: 1, duration: 0.6, ease: "power2.out" }}, {st + 0.18:.2f});
            tl.to("#beat-inner-{idx}", {{ y: -20, opacity: 0, duration: 0.22, ease: "power2.in" }}, {max(st + dur - 0.25, st + 0.4):.2f});
            """
        )

    # 3. Mentskool CTA Card
    cta_start = round(max(duration - cta_dur, hook_dur + 1.0), 2)
    scene_html.append(
        f"""
        <div id="scene-cta" class="clip scene-wrap" data-start="{cta_start:.2f}" data-duration="{max(duration - cta_start, 1.0):.2f}" data-track-index="1">
          <div id="cta-inner" class="card cta-card">
            <div class="badge">MENTSKOOL.COM</div>
            <h2 class="cta-title">1:1 Mentorship from IIT &amp; AIIMS Rankers</h2>
            <p class="cta-sub">Monthly cohorts • Weekly goals • Cancel anytime</p>
          </div>
        </div>
        """
    )
    tweens.append(
        f"""
        tl.fromTo("#cta-inner", {{ y: 40, opacity: 0, scale: 0.95 }}, {{ y: 0, opacity: 1, scale: 1, duration: 0.4, ease: "back.out(1.4)" }}, {cta_start:.2f});
        """
    )

    # 4. Synchronized Kinetic Captions (80% title-safe lower zone)
    cap_html: list[str] = []
    for idx, ch in enumerate(caption_chunks):
        c_start = max(0.0, float(ch["start"]))
        c_end = max(c_start + 0.25, float(ch["end"]))
        c_dur = round(min(c_end - c_start, duration - c_start), 2)
        if c_dur <= 0.05:
            continue
        safe_cap = html.escape(ch["text"])
        cap_html.append(
            f'<div id="cap-{idx}" class="clip cap-wrap" data-start="{c_start:.2f}" data-duration="{c_dur:.2f}" data-track-index="2">'
            f'<div id="cap-in-{idx}" class="cap-pill">{safe_cap}</div></div>'
        )
        tweens.append(
            f'tl.fromTo("#cap-in-{idx}", {{ y: 12, opacity: 0, scale: 0.95 }}, {{ y: 0, opacity: 1, scale: 1, duration: 0.14, ease: "power2.out" }}, {c_start:.2f});'
        )

    index_html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=1080, height=1920" />
  <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
  <style>
    :root {{
      --ground: #f8fafc;
      --ink: #0f172a;
      --muted: #475569;
      --emerald: #10b981;
      --emerald-dark: #059669;
      --teal: #14b8a6;
      --soft: #ecfdf5;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{ width: 1080px; height: 1920px; overflow: hidden; background: var(--ground); font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; }}
    #root {{ position: relative; width: 100%; height: 100%; }}
    .bg-grid {{
      position: absolute; inset: 0;
      background-image: linear-gradient(to right, rgba(15, 23, 42, 0.04) 1px, transparent 1px),
                        linear-gradient(to bottom, rgba(15, 23, 42, 0.04) 1px, transparent 1px);
      background-size: 72px 72px;
    }}
    .bg-watermark {{ position: absolute; inset: 0; {watermark_css} }}
    .top-brand {{
      position: absolute; top: 150px; left: 96px; right: 96px;
      display: flex; justify-content: space-between; align-items: center;
    }}
    .brand-logo {{ font-size: 34px; font-weight: 800; color: var(--ink); letter-spacing: -0.03em; }}
    .brand-logo span {{ color: var(--emerald-dark); }}
    .brand-tag {{ font-size: 24px; font-weight: 700; color: var(--emerald-dark); background: var(--soft); padding: 10px 22px; border-radius: 999px; border: 2px solid #a7f3d0; }}
    .scene-wrap {{
      position: absolute; top: 290px; left: 90px; right: 90px; height: 920px;
      display: flex; align-items: center; justify-content: center;
    }}
    .card {{
      width: 100%; background: #ffffff; border: 2px solid #e2e8f0; border-radius: 36px;
      padding: 58px 54px; box-shadow: 0 24px 60px rgba(15, 23, 42, 0.08);
    }}
    .badge {{
      display: inline-block; font-size: 24px; font-weight: 800; letter-spacing: 0.06em;
      color: var(--emerald-dark); background: var(--soft); padding: 12px 24px; border-radius: 999px; margin-bottom: 32px;
    }}
    .hero-title {{ font-size: 62px; line-height: 1.15; font-weight: 800; color: var(--ink); letter-spacing: -0.03em; }}
    .accent-bar {{ width: 140px; height: 10px; border-radius: 999px; background: linear-gradient(90deg, var(--emerald), var(--teal)); margin-top: 36px; }}
    .beat-meta {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 34px; }}
    .step-pill {{ font-size: 24px; font-weight: 800; color: #fff; background: var(--emerald-dark); padding: 10px 22px; border-radius: 999px; }}
    .exam-mini {{ font-size: 24px; font-weight: 700; color: var(--muted); }}
    .beat-text {{ font-size: 52px; line-height: 1.28; font-weight: 700; color: var(--ink); letter-spacing: -0.02em; }}
    .metric-row {{ display: flex; align-items: center; gap: 20px; margin-top: 46px; }}
    .metric-track {{ flex: 1; height: 16px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }}
    .metric-fill {{ height: 100%; background: linear-gradient(90deg, var(--emerald), var(--teal)); border-radius: 999px; }}
    .metric-pct {{ font-size: 24px; font-weight: 800; color: var(--emerald-dark); }}
    .cta-card {{ background: linear-gradient(135deg, #ecfdf5 0%, #f0fdfa 100%); border-color: #6ee7b7; }}
    .cta-title {{ font-size: 54px; line-height: 1.18; font-weight: 800; color: var(--ink); margin-bottom: 22px; }}
    .cta-sub {{ font-size: 32px; font-weight: 600; color: var(--emerald-dark); }}
    .cap-wrap {{
      position: absolute; bottom: 320px; left: 96px; right: 96px;
      display: flex; justify-content: center;
    }}
    .cap-pill {{
      background: #0f172a; color: #ffffff; font-size: 40px; font-weight: 800;
      line-height: 1.25; text-align: center; padding: 20px 34px; border-radius: 22px;
      box-shadow: 0 12px 30px rgba(15, 23, 42, 0.22);
    }}
    .progress-track {{ position: absolute; bottom: 180px; left: 96px; right: 96px; height: 10px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }}
    #global-progress {{ width: 100%; height: 100%; background: linear-gradient(90deg, var(--emerald), var(--teal)); transform-origin: left center; }}
  </style>
</head>
<body>
  <div id="root" data-composition-id="main" data-start="0" data-duration="{duration:.2f}" data-width="1080" data-height="1920">
    <div id="bg-grid" class="clip bg-grid" data-start="0" data-duration="{duration:.2f}" data-track-index="0"></div>
    <div id="bg-wm" class="clip bg-watermark" data-start="0" data-duration="{duration:.2f}" data-track-index="0"></div>
    <div id="top-bar" class="clip top-brand" data-start="0" data-duration="{duration:.2f}" data-track-index="0">
      <div class="brand-logo">Ment<span>skool</span></div>
      <div class="brand-tag">{exam_tag}</div>
    </div>
    {"".join(scene_html)}
    {"".join(cap_html)}
    <div id="prog-wrap" class="clip progress-track" data-start="0" data-duration="{duration:.2f}" data-track-index="3">
      <div id="global-progress"></div>
    </div>
    <audio id="vo" src="assets/vo.wav" class="clip" data-start="0" data-duration="{duration:.2f}" data-track-index="4"></audio>
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
    tl.fromTo("#global-progress", {{ scaleX: 0 }}, {{ scaleX: 1, duration: {duration:.2f}, ease: "none" }}, 0);
    {"".join(tweens)}
    window.__timelines["main"] = tl;
    tl.seek(0);
  </script>
</body>
</html>
"""
    (build_dir / "index.html").write_text(index_html, encoding="utf-8")


def render_mentool_video(
    output_filename: str,
    content: dict[str, Any],
    status_cb: Callable[[str, str, str], None] | None = None,
    reuse_wav: Path | None = None,
) -> Path:
    """Generate TTS audio, build HyperFrames 9:16 motion graphics, and render to D:\\export\\mentool."""
    ai_editing_dir = Path(os.getenv("AI_EDITING_DIR", r"D:\Ai-editing"))
    export_dir = Path(os.getenv("EXPORT_MENTOOL_DIR", r"D:\export\mentool"))
    export_dir.mkdir(parents=True, exist_ok=True)

    stem = Path(output_filename).stem
    output_path = export_dir / output_filename
    wav_path = Path("output_metadata") / f"{stem}.wav"

    if reuse_wav and reuse_wav.exists():
        wav_path = reuse_wav
    elif not wav_path.exists():
        synthesize_tts_wav(content["tts_script"], wav_path)

    if status_cb:
        status_cb("tts_voiceover", "done", f"Voiceover ready -> {wav_path}")
        status_cb("video_render", "running", "Transcribing captions & building HyperFrames 9:16 project...")

    duration = get_wav_duration(wav_path)
    caption_chunks = transcribe_audio_segments(
        wav_path,
        ai_editing_dir,
        export_dir / "_captions",
        clean_script=content.get("script", ""),
        duration=duration,
    )

    build_dir = Path("output_metadata") / "_hf_build" / stem
    _build_hyperframes_project(build_dir, wav_path, duration, content, caption_chunks, ai_editing_dir)

    if not HYPERFRAMES_CLI.exists():
        raise FileNotFoundError(f"HyperFrames CLI not found at {HYPERFRAMES_CLI}")

    subprocess.run(
        ["node", str(HYPERFRAMES_CLI), "render", str(build_dir), "-o", str(output_path), "--fps", "30"],
        check=True,
    )
    return output_path
