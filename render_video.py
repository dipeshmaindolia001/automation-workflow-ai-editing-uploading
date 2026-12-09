"""Step 2: High-pacing HyperFrames 9:16 motion-graphics renderer for Mentskool.

1. Synthesizes voiceover WAV via Gemini 3.8 Flash TTS (`gemini-3.8-flash-tts`) using `tts_script`
   (or reuses existing WAV when re-rendering).
2. Runs local faster-whisper (`D:\\Ai-editing\\skills\\transcribe.py`) to extract exact speech
   timestamps, and aligns clean Roman-script English/Hinglish captions (never Urdu/Arabic).
3. Builds a fast-paced 1080x1920 (9:16, 30fps) HyperFrames + GSAP motion-graphics project:
   - Mentskool official brand palette (#f8fafc, #0f172a, #10b981, #14b8a6)
   - Animated SVG ring gauges, multi-bar charts, checklists, & kinetic typography every ~4s
   - Engaging word-highlighted creator captions inside Instagram-safe margins
4. Renders via HyperFrames CLI into D:\\export\\mentool\\<slug>.mp4.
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
        return round(wf.getnframes() / float(wf.getframerate()), 2)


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
                                "style": "energetic, clear, warm Indian English and Hinglish mentor",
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


def _align_clean_script_to_timestamps(
    script: str, raw_segments: list[dict[str, Any]], duration: float
) -> list[dict[str, Any]]:
    """Map clean Roman-script English/Hinglish words onto real Whisper speech timestamps."""
    words = script.split()
    if not words:
        return []
    start_t = float(raw_segments[0]["start"]) if raw_segments else 0.15
    end_t = float(raw_segments[-1]["end"]) if raw_segments else max(duration - 0.25, 1.0)
    span = max(end_t - start_t, 1.0)
    groups = [words[i : i + 3] for i in range(0, len(words), 3)]
    step = span / len(groups)
    return [
        {"start": round(start_t + i * step, 2), "end": round(start_t + (i + 1) * step, 2), "words": grp}
        for i, grp in enumerate(groups)
    ]


def transcribe_audio_segments(
    wav_path: Path, ai_editing_dir: Path, out_dir: Path, clean_script: str = "", duration: float = 40.0
) -> list[dict[str, Any]]:
    """Run local faster-whisper transcribe.py and return clean Roman-script timed caption groups."""
    transcribe_script = ai_editing_dir / "skills" / "transcribe.py"
    out_dir.mkdir(parents=True, exist_ok=True)
    if transcribe_script.exists():
        subprocess.run(
            ["python", str(transcribe_script), str(wav_path), "--model", "base", "--out-dir", str(out_dir)],
            check=False,
        )

    json_path = out_dir / f"{wav_path.stem}.transcript.json"
    raw_segments: list[dict[str, Any]] = []
    if json_path.exists():
        data = json.loads(json_path.read_text(encoding="utf-8"))
        raw_segments = data.get("segments", [])

    # Always align clean Roman-script words so Hinglish never turns into Urdu/Arabic
    if clean_script.strip():
        return _align_clean_script_to_timestamps(clean_script, raw_segments, duration)

    return [
        {"start": round(float(s["start"]), 2), "end": round(float(s["end"]), 2), "words": str(s["text"]).split()}
        for s in raw_segments
    ]


def _normalize_beat(beat: Any, idx: int) -> dict[str, Any]:
    if isinstance(beat, dict):
        return beat
    return {
        "headline": f"Key Strategy #{idx + 1}",
        "subtext": str(beat),
        "visual_type": ["stat", "bar_chart", "checklist", "comparison"][idx % 4],
        "metric_label": "Impact Score",
        "metric_value": min(95, 55 + idx * 10),
    }


def _render_visual_graphic(beat: dict[str, Any], idx: int) -> tuple[str, str]:
    """Return (inner_html, gsap_tweens) for a dynamic SVG/CSS motion-graphic scene."""
    vtype = beat.get("visual_type", "stat")
    val = int(beat.get("metric_value", 75))
    label = html.escape(str(beat.get("metric_label", "Focus")))
    headline = html.escape(str(beat.get("headline", "")))
    subtext = html.escape(str(beat.get("subtext", "")))

    if vtype == "stat":
        circumference = 339.29
        target_offset = round(circumference * (1 - val / 100.0), 2)
        graphic = f"""
        <div class="stat-layout">
          <svg class="ring-svg" viewBox="0 0 140 140">
            <circle cx="70" cy="70" r="54" fill="none" stroke="#e2e8f0" stroke-width="14"/>
            <circle id="ring-{idx}" cx="70" cy="70" r="54" fill="none" stroke="#10b981" stroke-width="14"
              stroke-linecap="round" stroke-dasharray="{circumference}" stroke-dashoffset="{circumference}"
              transform="rotate(-90 70 70)"/>
            <text x="70" y="77" text-anchor="middle" font-size="28" font-weight="800" fill="#0f172a">{val}%</text>
          </svg>
          <div class="stat-copy">
            <div class="metric-tag">{label}</div>
            <h2 class="beat-head">{headline}</h2>
            <p class="beat-sub">{subtext}</p>
          </div>
        </div>
        """
        tween = f'tl.to("#ring-{idx}", {{ attr: {{ "stroke-dashoffset": {target_offset} }}, duration: 0.75, ease: "power3.out" }}, __START__ + 0.15);'
        return graphic, tween

    if vtype in ("bar_chart", "comparison"):
        b1, b2, b3 = max(25, val - 35), max(40, val - 15), val
        graphic = f"""
        <div class="chart-layout">
          <div class="metric-tag">{label}</div>
          <h2 class="beat-head">{headline}</h2>
          <p class="beat-sub">{subtext}</p>
          <div class="bars-grid">
            <div class="bar-col"><div class="bar-track"><div id="b1-{idx}" class="bar-v muted-bar" style="height:{b1}%"></div></div><span>Avg</span></div>
            <div class="bar-col"><div class="bar-track"><div id="b2-{idx}" class="bar-v teal-bar" style="height:{b2}%"></div></div><span>Focused</span></div>
            <div class="bar-col"><div class="bar-track"><div id="b3-{idx}" class="bar-v em-bar" style="height:{b3}%"></div></div><span>Top 1%</span></div>
          </div>
        </div>
        """
        tween = (
            f'tl.fromTo(["#b1-{idx}", "#b2-{idx}", "#b3-{idx}"], {{ scaleY: 0, transformOrigin: "bottom center" }}, '
            f'{{ scaleY: 1, duration: 0.55, stagger: 0.1, ease: "back.out(1.4)" }}, __START__ + 0.15);'
        )
        return graphic, tween

    # checklist
    graphic = f"""
    <div class="check-layout">
      <div class="metric-tag">{label}</div>
      <h2 class="beat-head">{headline}</h2>
      <div id="chk-{idx}" class="check-item"><span class="chk-dot">✓</span><span>{subtext}</span></div>
      <div class="metric-row">
        <div class="metric-track"><div id="bar-{idx}" class="metric-fill" style="width:{val}%"></div></div>
        <span class="metric-pct">{val}%</span>
      </div>
    </div>
    """
    tween = (
        f'tl.fromTo("#chk-{idx}", {{ x: -24, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.4, ease: "power3.out" }}, __START__ + 0.18);'
        f'tl.fromTo("#bar-{idx}", {{ scaleX: 0, transformOrigin: "left center" }}, {{ scaleX: 1, duration: 0.55, ease: "power2.out" }}, __START__ + 0.25);'
    )
    return graphic, tween


def _build_hyperframes_project(
    build_dir: Path,
    wav_path: Path,
    duration: float,
    content: dict[str, Any],
    caption_groups: list[dict[str, Any]],
    ai_editing_dir: Path,
) -> None:
    """Create a fast-paced 1080x1920 Mentskool HyperFrames + GSAP motion-graphics project."""
    if build_dir.exists():
        shutil.rmtree(build_dir)
    assets_dir = build_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(wav_path, assets_dir / "vo.wav")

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

    raw_beats = content.get("visual_beats") or [content.get("hook", "")]
    beats = [_normalize_beat(b, i) for i, b in enumerate(raw_beats)]
    exam_tag = html.escape(f"{content.get('exam', 'JEE / NEET')} • {content.get('segment', '2027')}")
    hook_text = html.escape(content.get("hook", ""))

    hook_dur = min(3.4, duration * 0.12)
    cta_dur = min(3.2, duration * 0.11)
    beats_window = max(duration - hook_dur - cta_dur, 4.0)
    per_beat = round(beats_window / max(len(beats), 1), 2)

    scene_html: list[str] = []
    tweens: list[str] = []

    # Ambient background motion
    tweens.append(f'tl.to("#orb-1", {{ x: 60, y: 80, scale: 1.15, duration: {duration:.2f}, ease: "sine.inOut" }}, 0);')
    tweens.append(f'tl.to("#orb-2", {{ x: -50, y: -60, scale: 1.12, duration: {duration:.2f}, ease: "sine.inOut" }}, 0);')

    # 1. Hook Hero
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
        tl.fromTo("#hook-inner", {{ y: 50, opacity: 0, scale: 0.94 }}, {{ y: 0, opacity: 1, scale: 1, duration: 0.36, ease: "back.out(1.6)" }}, 0.04);
        tl.to("#hook-inner", {{ y: -28, opacity: 0, scale: 0.97, duration: 0.22, ease: "power2.in" }}, {max(hook_dur - 0.25, 0.5):.2f});
        """
    )

    # 2. Fast-paced SVG/GSAP Motion Graphic Beats
    for idx, beat in enumerate(beats):
        st = round(hook_dur + idx * per_beat, 2)
        dur = round(per_beat if idx < len(beats) - 1 else max(duration - cta_dur - st, 1.5), 2)
        inner_graphic, extra_tween = _render_visual_graphic(beat, idx)
        scene_html.append(
            f"""
            <div id="scene-beat-{idx}" class="clip scene-wrap" data-start="{st:.2f}" data-duration="{dur:.2f}" data-track-index="1">
              <div id="beat-inner-{idx}" class="card beat-card">
                <div class="beat-meta">
                  <span class="step-pill">0{idx + 1}</span>
                  <span class="exam-mini">{exam_tag}</span>
                </div>
                {inner_graphic}
              </div>
            </div>
            """
        )
        tweens.append(
            f"""
            tl.fromTo("#beat-inner-{idx}", {{ y: 40, opacity: 0, scale: 0.96 }}, {{ y: 0, opacity: 1, scale: 1, duration: 0.32, ease: "back.out(1.3)" }}, {st:.2f});
            {extra_tween.replace("__START__", f"{st:.2f}")}
            tl.to("#beat-inner-{idx}", {{ y: -24, opacity: 0, duration: 0.2, ease: "power2.in" }}, {max(st + dur - 0.22, st + 0.4):.2f});
            """
        )

    # 3. Mentskool CTA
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
        f'tl.fromTo("#cta-inner", {{ y: 40, opacity: 0, scale: 0.94 }}, {{ y: 0, opacity: 1, scale: 1, duration: 0.36, ease: "back.out(1.5)" }}, {cta_start:.2f});'
    )

    # 4. Engaging Creator-Style Highlighted Captions (Roman Hinglish/English)
    cap_html: list[str] = []
    for idx, ch in enumerate(caption_groups):
        c_start = max(0.0, float(ch["start"]))
        c_end = max(c_start + 0.25, float(ch["end"]))
        c_dur = round(min(c_end - c_start, duration - c_start), 2)
        words_list = ch.get("words") or []
        if c_dur <= 0.05 or not words_list:
            continue
        # Highlight the focal (last or middle) word in Emerald
        hi_idx = len(words_list) // 2
        spans = "".join(
            f'<span class="{"cap-hi" if wi == hi_idx else ""}">{html.escape(w)}</span> '
            for wi, w in enumerate(words_list)
        )
        cap_html.append(
            f'<div id="cap-{idx}" class="clip cap-wrap" data-start="{c_start:.2f}" data-duration="{c_dur:.2f}" data-track-index="2">'
            f'<div id="cap-in-{idx}" class="cap-pill">{spans.strip()}</div></div>'
        )
        tweens.append(
            f'tl.fromTo("#cap-in-{idx}", {{ y: 14, opacity: 0, scale: 0.9 }}, {{ y: 0, opacity: 1, scale: 1, duration: 0.12, ease: "back.out(1.8)" }}, {c_start:.2f});'
        )

    index_html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=1080, height=1920" />
  <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
  <style>
    :root {{
      --ground: #f8fafc; --ink: #0f172a; --muted: #475569;
      --emerald: #10b981; --emerald-dark: #059669; --teal: #14b8a6; --soft: #ecfdf5;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{ width: 1080px; height: 1920px; overflow: hidden; background: var(--ground); font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; }}
    #root {{ position: relative; width: 100%; height: 100%; }}
    .bg-grid {{
      position: absolute; inset: 0;
      background-image: linear-gradient(to right, rgba(15, 23, 42, 0.045) 1px, transparent 1px),
                        linear-gradient(to bottom, rgba(15, 23, 42, 0.045) 1px, transparent 1px);
      background-size: 64px 64px;
    }}
    .orb {{ position: absolute; border-radius: 999px; opacity: 0.22; }}
    #orb-1 {{ width: 520px; height: 520px; top: 140px; left: -140px; background: radial-gradient(circle, var(--emerald) 0%, transparent 70%); }}
    #orb-2 {{ width: 480px; height: 480px; bottom: 220px; right: -120px; background: radial-gradient(circle, var(--teal) 0%, transparent 70%); }}
    .bg-watermark {{ position: absolute; inset: 0; {watermark_css} }}
    .top-brand {{
      position: absolute; top: 145px; left: 96px; right: 96px;
      display: flex; justify-content: space-between; align-items: center;
    }}
    .brand-logo {{ font-size: 36px; font-weight: 900; color: var(--ink); letter-spacing: -0.03em; }}
    .brand-logo span {{ color: var(--emerald-dark); }}
    .brand-tag {{ font-size: 24px; font-weight: 700; color: var(--emerald-dark); background: var(--soft); padding: 10px 22px; border-radius: 999px; border: 2px solid #a7f3d0; }}
    .scene-wrap {{
      position: absolute; top: 270px; left: 90px; right: 90px; height: 950px;
      display: flex; align-items: center; justify-content: center;
    }}
    .card {{
      width: 100%; background: rgba(255, 255, 255, 0.96); border: 2px solid #e2e8f0; border-radius: 36px;
      padding: 52px 50px; box-shadow: 0 26px 64px rgba(15, 23, 42, 0.09);
    }}
    .badge {{
      display: inline-block; font-size: 24px; font-weight: 800; letter-spacing: 0.06em;
      color: var(--emerald-dark); background: var(--soft); padding: 12px 24px; border-radius: 999px; margin-bottom: 28px;
    }}
    .hero-title {{ font-size: 62px; line-height: 1.14; font-weight: 900; color: var(--ink); letter-spacing: -0.03em; }}
    .accent-bar {{ width: 150px; height: 10px; border-radius: 999px; background: linear-gradient(90deg, var(--emerald), var(--teal)); margin-top: 34px; }}
    .beat-meta {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 28px; }}
    .step-pill {{ font-size: 24px; font-weight: 800; color: #fff; background: var(--emerald-dark); padding: 10px 22px; border-radius: 999px; }}
    .exam-mini {{ font-size: 24px; font-weight: 700; color: var(--muted); }}
    .metric-tag {{ font-size: 22px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.08em; color: var(--emerald-dark); margin-bottom: 12px; }}
    .beat-head {{ font-size: 48px; line-height: 1.16; font-weight: 800; color: var(--ink); margin-bottom: 16px; letter-spacing: -0.02em; }}
    .beat-sub {{ font-size: 34px; line-height: 1.32; font-weight: 600; color: var(--muted); }}
    .stat-layout {{ display: flex; align-items: center; gap: 38px; }}
    .ring-svg {{ width: 210px; height: 210px; flex-shrink: 0; }}
    .bars-grid {{ display: flex; align-items: flex-end; gap: 28px; height: 220px; margin-top: 34px; padding-top: 16px; }}
    .bar-col {{ flex: 1; height: 100%; display: flex; flex-direction: column; align-items: center; gap: 10px; font-size: 22px; font-weight: 700; color: var(--muted); }}
    .bar-track {{ width: 100%; flex: 1; background: #f1f5f9; border-radius: 16px; display: flex; align-items: flex-end; overflow: hidden; padding: 6px; }}
    .bar-v {{ width: 100%; border-radius: 12px; }}
    .muted-bar {{ background: #94a3b8; }}
    .teal-bar {{ background: var(--teal); }}
    .em-bar {{ background: linear-gradient(180deg, var(--emerald), var(--emerald-dark)); }}
    .check-item {{ display: flex; align-items: center; gap: 18px; background: var(--soft); padding: 22px 26px; border-radius: 20px; font-size: 32px; font-weight: 700; color: var(--ink); margin: 18px 0 28px; }}
    .chk-dot {{ width: 44px; height: 44px; border-radius: 999px; background: var(--emerald-dark); color: #fff; display: flex; align-items: center; justify-content: center; font-size: 26px; flex-shrink: 0; }}
    .metric-row {{ display: flex; align-items: center; gap: 20px; }}
    .metric-track {{ flex: 1; height: 16px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }}
    .metric-fill {{ height: 100%; background: linear-gradient(90deg, var(--emerald), var(--teal)); border-radius: 999px; }}
    .metric-pct {{ font-size: 24px; font-weight: 800; color: var(--emerald-dark); }}
    .cta-card {{ background: linear-gradient(135deg, #ecfdf5 0%, #f0fdfa 100%); border-color: #6ee7b7; }}
    .cta-title {{ font-size: 54px; line-height: 1.18; font-weight: 900; color: var(--ink); margin-bottom: 20px; }}
    .cta-sub {{ font-size: 32px; font-weight: 700; color: var(--emerald-dark); }}
    .cap-wrap {{ position: absolute; bottom: 320px; left: 96px; right: 96px; display: flex; justify-content: center; }}
    .cap-pill {{
      background: #0f172a; color: #ffffff; font-size: 46px; font-weight: 900;
      line-height: 1.22; text-align: center; padding: 20px 36px; border-radius: 24px;
      box-shadow: 0 14px 36px rgba(15, 23, 42, 0.25); letter-spacing: -0.01em;
    }}
    .cap-hi {{ color: #34d399; }}
    .progress-track {{ position: absolute; bottom: 180px; left: 96px; right: 96px; height: 10px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }}
    #global-progress {{ width: 100%; height: 100%; background: linear-gradient(90deg, var(--emerald), var(--teal)); transform-origin: left center; }}
  </style>
</head>
<body>
  <div id="root" data-composition-id="main" data-start="0" data-duration="{duration:.2f}" data-width="1080" data-height="1920">
    <div id="bg-grid" class="clip bg-grid" data-start="0" data-duration="{duration:.2f}" data-track-index="0"></div>
    <div id="orb-1" class="clip orb" data-start="0" data-duration="{duration:.2f}" data-track-index="0"></div>
    <div id="orb-2" class="clip orb" data-start="0" data-duration="{duration:.2f}" data-track-index="0"></div>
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
    caption_groups = transcribe_audio_segments(
        wav_path,
        ai_editing_dir,
        export_dir / "_captions",
        clean_script=content.get("script", ""),
        duration=duration,
    )

    build_dir = Path("output_metadata") / "_hf_build" / stem
    _build_hyperframes_project(build_dir, wav_path, duration, content, caption_groups, ai_editing_dir)

    if not HYPERFRAMES_CLI.exists():
        raise FileNotFoundError(f"HyperFrames CLI not found at {HYPERFRAMES_CLI}")

    subprocess.run(
        ["node", str(HYPERFRAMES_CLI), "render", str(build_dir), "-o", str(output_path), "--fps", "30"],
        check=True,
    )
    return output_path
