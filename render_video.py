"""Step 2: High-pacing HyperFrames 9:16 motion-graphics renderer for Mentskool.

Matches reference style (ig-reel-1 / ig-reel-2):
- Warm cream light canvas (#FAF8F3) with Mentskool Emerald (#10b981 / #059669) & Teal (#14b8a6)
- Bold, short, animated Main Heading banner in the opening seconds
- Progressive word-by-word reveal captions synced to exact Whisper `--language en` word timestamps
- Fast-paced SVG/GSAP motion-graphic cards (ring gauges, bar charts, checklists) in the lower card
- Renders via HyperFrames CLI into D:\\export\\mentool\\<slug>.mp4
"""

from __future__ import annotations

import base64
import difflib
import html
import json
import os
import re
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


def _fix_caption_acronyms(word: str) -> str:
    """Restore proper spelling for JEE, NEET, Mentskool, IITians, PYQ, IIT, AIIMS in captions & cards."""
    cleaned = re.sub(r"\b(mentschool|ment\s*school|mentool|mentscool|mentskool)\b", "Mentskool", word, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(itns|iitians|i\s*i\s*tians|itians)\b", "IITians", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(itn|iitian|i\s*i\s*tian|itian)\b", "IITian", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(jee|gee)\b", "JEE", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(neet|neat)\b", "NEET", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bpyqs?\b", lambda m: "PYQs" if m.group(0).lower().endswith("s") else "PYQ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\biits?\b", lambda m: "IITs" if m.group(0).lower().endswith("s") else "IIT", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\baiims\b", "AIIMS", cleaned, flags=re.IGNORECASE)
    return cleaned


def transcribe_word_groups(
    wav_path: Path, ai_editing_dir: Path, out_dir: Path, duration: float, clean_script: str = ""
) -> list[dict[str, Any]]:
    """Run transcribe.py for exact speech segment timestamps, then lock clean script words onto them."""
    transcribe_script = ai_editing_dir / "skills" / "transcribe.py"
    out_dir.mkdir(parents=True, exist_ok=True)
    if transcribe_script.exists():
        subprocess.run(
            [
                "python",
                str(transcribe_script),
                str(wav_path),
                "--model",
                "base",
                "--language",
                "en",
                "--out-dir",
                str(out_dir),
            ],
            check=False,
        )

    json_path = out_dir / f"{wav_path.stem}.transcript.json"
    segments: list[dict[str, Any]] = []
    if json_path.exists():
        data = json.loads(json_path.read_text(encoding="utf-8"))
        segments = data.get("segments", [])

    # Anchor-locked word alignment: pin clean_script words to exact Whisper word timestamps via SequenceMatcher
    clean_words = [_fix_caption_acronyms(w) for w in clean_script.split() if w.strip()]
    whisper_words: list[dict[str, Any]] = []
    for seg in segments:
        for w in seg.get("words") or []:
            txt = str(w.get("word", "")).strip()
            if txt:
                whisper_words.append({"text": txt, "start": float(w["start"]), "end": float(w["end"])})

    if clean_words and whisper_words:
        norm_clean = [re.sub(r"[^a-z0-9]", "", _fix_caption_acronyms(w).lower()) for w in clean_words]
        norm_whisp = [re.sub(r"[^a-z0-9]", "", _fix_caption_acronyms(w["text"]).lower()) for w in whisper_words]
        sm = difflib.SequenceMatcher(None, norm_clean, norm_whisp, autojunk=False)
        anchors: dict[int, tuple[float, float]] = {}
        for i, j, n in sm.get_matching_blocks():
            for k in range(n):
                anchors[i + k] = (whisper_words[j + k]["start"], whisper_words[j + k]["end"])

        # Interpolate unanchored spans strictly between adjacent anchor timestamps
        words = []
        sorted_idx = sorted(anchors.keys())
        last_ci = -1
        last_t = whisper_words[0]["start"]
        for ci in sorted_idx + [len(clean_words)]:
            next_t = anchors[ci][0] if ci < len(clean_words) else max(whisper_words[-1]["end"], duration - 0.1)
            gap_count = ci - last_ci - 1
            if gap_count > 0:
                span = max(next_t - last_t, 0.15 * gap_count)
                step = span / gap_count
                for g in range(gap_count):
                    c_pos = last_ci + 1 + g
                    words.append(
                        {
                            "text": clean_words[c_pos],
                            "start": round(last_t + g * step, 2),
                            "end": round(last_t + (g + 1) * step, 2),
                        }
                    )
            if ci < len(clean_words):
                a_s, a_e = anchors[ci]
                words.append({"text": clean_words[ci], "start": round(a_s, 2), "end": round(max(a_e, a_s + 0.12), 2)})
                last_t = max(a_e, a_s + 0.12)
            last_ci = ci
    elif clean_words:
        step = max(duration - 0.3, 1.0) / len(clean_words)
        words = [
            {"text": cw, "start": round(0.15 + i * step, 2), "end": round(0.15 + (i + 1) * step, 2)}
            for i, cw in enumerate(clean_words)
        ]
    else:
        words = [
            {"text": _fix_caption_acronyms(w["text"]), "start": w["start"], "end": w["end"]}
            for w in whisper_words
        ]

    if not words:
        return []

    groups: list[dict[str, Any]] = []
    buf: list[dict[str, Any]] = []
    for i, w in enumerate(words):
        buf.append(w)
        is_end = len(buf) >= 5 or w["text"].endswith((".", "!", "?", ",")) or i == len(words) - 1
        if is_end:
            next_start = words[i + 1]["start"] if i + 1 < len(words) else duration
            groups.append(
                {
                    "start": round(buf[0]["start"], 2),
                    "end": round(min(max(buf[-1]["end"] + 0.15, buf[0]["start"] + 0.4), next_start), 2),
                    "words": buf,
                }
            )
            buf = []
    return groups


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
    """Return (inner_html, gsap_tweens) for rich animated SVG/CSS motion graphics."""
    vtype = beat.get("visual_type", "stat")
    val = int(beat.get("metric_value", 75))
    label = html.escape(_fix_caption_acronyms(str(beat.get("metric_label", "Focus"))))
    headline = html.escape(_fix_caption_acronyms(str(beat.get("headline", ""))))
    subtext = html.escape(_fix_caption_acronyms(str(beat.get("subtext", ""))))

    if vtype == "vs_matrix":
        left_title = html.escape(str(beat.get("left_title", "Offline Coaching")))
        right_title = html.escape(str(beat.get("right_title", "Online + Mentor")))
        left_pts = beat.get("left_points") or ["Rs 1.5L+ / year", "2 hrs daily travel", "100+ batch size"]
        right_pts = beat.get("right_points") or ["Flexible monthly", "Zero travel time", "1:1 weekly focus"]
        l_logo = f'<img src="{html.escape(str(beat["left_logo_asset"]))}" class="vs-logo" alt="{left_title}" />' if beat.get("left_logo_asset") else ""
        r_logo = f'<img src="{html.escape(str(beat["right_logo_asset"]))}" class="vs-logo" alt="{right_title}" />' if beat.get("right_logo_asset") else ""
        is_neutral = bool(beat.get("neutral_vs"))
        l_col_cls = "vs-col vs-neutral-l" if is_neutral else "vs-col vs-left"
        r_col_cls = "vs-col vs-neutral-r" if is_neutral else "vs-col vs-right"
        l_head_cls = "vs-head neutral-head" if is_neutral else "vs-head bad-head"
        r_head_cls = "vs-head good-head"
        l_sym = "•" if is_neutral else "✕"
        r_sym = "✓"
        l_row_cls = "vs-row neutral-row" if is_neutral else "vs-row bad-row"
        l_items = "".join(
            f'<div id="vsl-{idx}-{ri}" class="{l_row_cls}"><span>{l_sym}</span>{html.escape(str(p))}</div>'
            for ri, p in enumerate(left_pts[:3])
        )
        r_items = "".join(
            f'<div id="vsr-{idx}-{ri}" class="vs-row good-row"><span>{r_sym}</span>{html.escape(str(p))}</div>'
            for ri, p in enumerate(right_pts[:3])
        )
        graphic = f"""
        <div class="story-layout">
          <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
          <h2 class="beat-head">{headline}</h2>
          <div class="vs-grid">
            <div id="vs-l-{idx}" class="{l_col_cls}">
              {l_logo}
              <div class="{l_head_cls}">{left_title}</div>
              {l_items}
            </div>
            <div id="vs-badge-{idx}" class="vs-badge">VS</div>
            <div id="vs-r-{idx}" class="{r_col_cls}">
              {r_logo}
              <div class="{r_head_cls}">{right_title}</div>
              {r_items}
            </div>
          </div>
        </div>
        """
        tween = (
            f'tl.fromTo("#vs-l-{idx}", {{ x: -28, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.32, ease: "power3.out" }}, __START__ + 0.08);'
            f'tl.fromTo("#vs-r-{idx}", {{ x: 28, opacity: 0, scale: 0.95 }}, {{ x: 0, opacity: 1, scale: 1, duration: 0.36, ease: "back.out(1.5)" }}, __START__ + 0.16);'
            f'tl.fromTo("#vs-badge-{idx}", {{ scale: 0, rotation: -20 }}, {{ scale: 1, rotation: 0, duration: 0.35, ease: "back.out(2)" }}, __START__ + 0.22);'
            f'tl.fromTo(["#vsl-{idx}-0", "#vsr-{idx}-0", "#vsl-{idx}-1", "#vsr-{idx}-1", "#vsl-{idx}-2", "#vsr-{idx}-2"], '
            f'{{ y: 10, opacity: 0 }}, {{ y: 0, opacity: 1, duration: 0.25, stagger: 0.12, ease: "power2.out" }}, __START__ + 0.28);'
        )
        return graphic, tween

    if vtype == "score_bars":
        items = beat.get("bars") or [
            {"name": "NCERT Core", "pct": 85},
            {"name": "PYQ Patterns", "pct": 78},
            {"name": "Extra Books", "pct": 30},
        ]
        rows_html = []
        bar_ids = []
        for bi, it in enumerate(items[:3]):
            bname = html.escape(str(it.get("name", f"Item {bi+1}")))
            bpct = int(it.get("pct", 70))
            bid = f"sb-{idx}-{bi}"
            bar_ids.append(f'"#{bid}"')
            rows_html.append(
                f'<div class="sb-row"><div class="sb-top"><span>{bname}</span><span class="sb-pct">{bpct}%</span></div>'
                f'<div class="sb-track"><div id="{bid}" class="sb-fill" style="width:{bpct}%"></div></div></div>'
            )
        graphic = f"""
        <div class="story-layout">
          <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
          <h2 class="beat-head">{headline}</h2>
          <p class="beat-sub">{subtext}</p>
          <div class="sb-wrap">{"".join(rows_html)}</div>
        </div>
        """
        tween = (
            f'tl.fromTo([{", ".join(bar_ids)}], {{ scaleX: 0, transformOrigin: "left center" }}, '
            f'{{ scaleX: 1, duration: 0.6, stagger: 0.16, ease: "power3.out" }}, __START__ + 0.15);'
        )
        return graphic, tween

    if vtype == "image_card" and beat.get("image_asset"):
        img_src = html.escape(str(beat["image_asset"]))
        graphic = f"""
        <div class="story-layout">
          <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
          <h2 class="beat-head">{headline}</h2>
          <div class="photo-frame">
            <img id="photo-{idx}" src="{img_src}" class="photo-img" alt="{headline}" />
          </div>
          <p class="beat-sub" style="margin-top:16px;">{subtext}</p>
        </div>
        """
        tween = f'tl.fromTo("#photo-{idx}", {{ scale: 1.0, transformOrigin: "center top" }}, {{ scale: 1.06, duration: 4.5, ease: "sine.inOut" }}, __START__);'
        return graphic, tween

    if vtype == "story_scene":
        # Lemo-Opuscar inspired animated stick-figure mentor + aspirant + lightbulb insight
        graphic = f"""
        <div class="story-layout">
          <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
          <h2 class="beat-head">{headline}</h2>
          <p class="beat-sub">{subtext}</p>
          <svg class="story-svg" viewBox="0 0 520 190">
            <line x1="20" y1="168" x2="500" y2="168" stroke="#cbd5e1" stroke-width="4" stroke-linecap="round"/>
            <g id="stu-{idx}">
              <circle cx="120" cy="66" r="18" fill="#ffffff" stroke="#0f172a" stroke-width="5"/>
              <line x1="120" y1="84" x2="120" y2="132" stroke="#0f172a" stroke-width="5" stroke-linecap="round"/>
              <line id="stu-arm-{idx}" x1="120" y1="102" x2="156" y2="92" stroke="#0f172a" stroke-width="5" stroke-linecap="round"/>
              <line x1="120" y1="102" x2="92" y2="118" stroke="#0f172a" stroke-width="5" stroke-linecap="round"/>
              <line x1="120" y1="132" x2="100" y2="166" stroke="#0f172a" stroke-width="5" stroke-linecap="round"/>
              <line x1="120" y1="132" x2="140" y2="166" stroke="#0f172a" stroke-width="5" stroke-linecap="round"/>
              <rect x="148" y="114" width="38" height="24" rx="4" fill="#ecfdf5" stroke="#059669" stroke-width="3"/>
            </g>
            <g id="bulb-{idx}">
              <circle cx="260" cy="40" r="18" fill="#fef3c7" stroke="#f59e0b" stroke-width="3"/>
              <text x="260" y="47" text-anchor="middle" font-size="20">💡</text>
            </g>
            <path id="arc-{idx}" d="M 185 84 Q 260 36 335 84" fill="none" stroke="#10b981" stroke-width="4" stroke-dasharray="220" stroke-dashoffset="220" stroke-linecap="round"/>
            <g id="men-{idx}">
              <circle cx="390" cy="58" r="20" fill="#ecfdf5" stroke="#059669" stroke-width="5"/>
              <line x1="390" y1="78" x2="390" y2="130" stroke="#059669" stroke-width="5" stroke-linecap="round"/>
              <line id="men-arm-{idx}" x1="390" y1="98" x2="350" y2="86" stroke="#059669" stroke-width="5" stroke-linecap="round"/>
              <line x1="390" y1="98" x2="424" y2="116" stroke="#059669" stroke-width="5" stroke-linecap="round"/>
              <line x1="390" y1="130" x2="370" y2="166" stroke="#059669" stroke-width="5" stroke-linecap="round"/>
              <line x1="390" y1="130" x2="410" y2="166" stroke="#059669" stroke-width="5" stroke-linecap="round"/>
              <rect x="342" y="16" width="96" height="22" rx="11" fill="#059669"/>
              <text x="390" y="31" text-anchor="middle" font-size="11" font-weight="800" fill="#ffffff">MENTOR</text>
            </g>
          </svg>
        </div>
        """
        tween = (
            f'tl.fromTo("#stu-{idx}", {{ x: -24, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.35, ease: "back.out(1.4)" }}, __START__ + 0.08);'
            f'tl.fromTo("#men-{idx}", {{ x: 24, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.35, ease: "back.out(1.4)" }}, __START__ + 0.14);'
            f'tl.to("#arc-{idx}", {{ attr: {{ "stroke-dashoffset": 0 }}, duration: 0.6, ease: "power2.out" }}, __START__ + 0.22);'
            f'tl.fromTo("#bulb-{idx}", {{ scale: 0, y: 14, opacity: 0, transformOrigin: "center" }}, {{ scale: 1, y: 0, opacity: 1, duration: 0.4, ease: "back.out(2)" }}, __START__ + 0.45);'
            f'tl.to("#stu-arm-{idx}", {{ rotation: -14, transformOrigin: "120px 102px", duration: 0.6, yoyo: true, repeat: 2, ease: "sine.inOut" }}, __START__ + 0.3);'
            f'tl.to("#men-arm-{idx}", {{ rotation: 12, transformOrigin: "390px 98px", duration: 0.6, yoyo: true, repeat: 2, ease: "sine.inOut" }}, __START__ + 0.35);'
        )
        return graphic, tween

    if vtype == "concept_web":
        graphic = f"""
        <div class="story-layout">
          <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
          <h2 class="beat-head">{headline}</h2>
          <p class="beat-sub">{subtext}</p>
          <svg class="story-svg" viewBox="0 0 520 185">
            <line id="cw-l1-{idx}" x1="260" y1="92" x2="105" y2="42" stroke="#10b981" stroke-width="4" stroke-dasharray="180" stroke-dashoffset="180"/>
            <line id="cw-l2-{idx}" x1="260" y1="92" x2="415" y2="42" stroke="#14b8a6" stroke-width="4" stroke-dasharray="180" stroke-dashoffset="180"/>
            <line id="cw-l3-{idx}" x1="260" y1="92" x2="105" y2="146" stroke="#14b8a6" stroke-width="4" stroke-dasharray="180" stroke-dashoffset="180"/>
            <line id="cw-l4-{idx}" x1="260" y1="92" x2="415" y2="146" stroke="#10b981" stroke-width="4" stroke-dasharray="180" stroke-dashoffset="180"/>
            <g id="cw-core-{idx}"><rect x="195" y="66" width="130" height="52" rx="26" fill="#0f172a"/><text x="260" y="98" text-anchor="middle" font-size="16" font-weight="800" fill="#fff">CORE SYSTEM</text></g>
            <g id="cw-n1-{idx}"><rect x="45" y="22" width="120" height="38" rx="19" fill="#ecfdf5" stroke="#10b981" stroke-width="3"/><text x="105" y="47" text-anchor="middle" font-size="14" font-weight="800" fill="#059669">NCERT</text></g>
            <g id="cw-n2-{idx}"><rect x="355" y="22" width="120" height="38" rx="19" fill="#ecfdf5" stroke="#14b8a6" stroke-width="3"/><text x="415" y="47" text-anchor="middle" font-size="14" font-weight="800" fill="#0d9488">PYQs</text></g>
            <g id="cw-n3-{idx}"><rect x="45" y="126" width="120" height="38" rx="19" fill="#ecfdf5" stroke="#14b8a6" stroke-width="3"/><text x="105" y="151" text-anchor="middle" font-size="14" font-weight="800" fill="#0d9488">MOCKS</text></g>
            <g id="cw-n4-{idx}"><rect x="355" y="126" width="120" height="38" rx="19" fill="#ecfdf5" stroke="#10b981" stroke-width="3"/><text x="415" y="151" text-anchor="middle" font-size="14" font-weight="800" fill="#059669">REVIEW</text></g>
          </svg>
        </div>
        """
        tween = (
            f'tl.fromTo("#cw-core-{idx}", {{ scale: 0.6, opacity: 0, transformOrigin: "center" }}, {{ scale: 1, opacity: 1, duration: 0.35, ease: "back.out(1.7)" }}, __START__ + 0.08);'
            f'tl.to(["#cw-l1-{idx}", "#cw-l2-{idx}", "#cw-l3-{idx}", "#cw-l4-{idx}"], {{ attr: {{ "stroke-dashoffset": 0 }}, duration: 0.45, stagger: 0.06, ease: "power2.out" }}, __START__ + 0.2);'
            f'tl.fromTo(["#cw-n1-{idx}", "#cw-n2-{idx}", "#cw-n3-{idx}", "#cw-n4-{idx}"], {{ scale: 0.5, opacity: 0, transformOrigin: "center" }}, {{ scale: 1, opacity: 1, duration: 0.35, stagger: 0.08, ease: "back.out(1.8)" }}, __START__ + 0.32);'
        )
        return graphic, tween

    if vtype == "split_compare":
        graphic = f"""
        <div class="story-layout">
          <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
          <h2 class="beat-head">{headline}</h2>
          <p class="beat-sub">{subtext}</p>
          <svg class="story-svg" viewBox="0 0 520 160">
            <g id="sc-bad-{idx}">
              <rect x="20" y="20" width="220" height="120" rx="22" fill="#fef2f2" stroke="#fca5a5" stroke-width="3"/>
              <text x="130" y="64" text-anchor="middle" font-size="22" font-weight="900" fill="#dc2626">✕ Random</text>
              <text x="130" y="98" text-anchor="middle" font-size="15" font-weight="700" fill="#7f1d1d">Low retention</text>
            </g>
            <g id="sc-good-{idx}">
              <rect x="280" y="20" width="220" height="120" rx="22" fill="#ecfdf5" stroke="#10b981" stroke-width="3"/>
              <text x="390" y="64" text-anchor="middle" font-size="22" font-weight="900" fill="#059669">✓ Structured</text>
              <text x="390" y="98" text-anchor="middle" font-size="15" font-weight="700" fill="#064e3b">Top 1% system</text>
            </g>
          </svg>
        </div>
        """
        tween = (
            f'tl.fromTo("#sc-bad-{idx}", {{ x: -24, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.35, ease: "power3.out" }}, __START__ + 0.1);'
            f'tl.fromTo("#sc-good-{idx}", {{ x: 24, opacity: 0, scale: 0.92 }}, {{ x: 0, opacity: 1, scale: 1, duration: 0.4, ease: "back.out(1.6)" }}, __START__ + 0.25);'
        )
        return graphic, tween

    if vtype == "funnel":
        graphic = f"""
        <div class="story-layout">
          <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
          <h2 class="beat-head">{headline}</h2>
          <p class="beat-sub">{subtext}</p>
          <svg class="story-svg" viewBox="0 0 520 165">
            <g id="fn-1-{idx}"><rect x="60" y="14" width="400" height="40" rx="14" fill="#e2e8f0"/><text x="260" y="40" text-anchor="middle" font-size="16" font-weight="800" fill="#334155">Full Syllabus</text></g>
            <g id="fn-2-{idx}"><rect x="120" y="64" width="280" height="40" rx="14" fill="#99f6e4"/><text x="260" y="90" text-anchor="middle" font-size="16" font-weight="800" fill="#0f766e">High-Yield Topics</text></g>
            <g id="fn-3-{idx}"><rect x="175" y="114" width="170" height="40" rx="14" fill="#059669"/><text x="260" y="140" text-anchor="middle" font-size="16" font-weight="800" fill="#ffffff">{val}% Rank ROI</text></g>
          </svg>
        </div>
        """
        tween = (
            f'tl.fromTo(["#fn-1-{idx}", "#fn-2-{idx}", "#fn-3-{idx}"], {{ y: -14, opacity: 0, scaleX: 0.85, transformOrigin: "center" }}, '
            f'{{ y: 0, opacity: 1, scaleX: 1, duration: 0.36, stagger: 0.14, ease: "back.out(1.5)" }}, __START__ + 0.12);'
        )
        return graphic, tween

    if vtype == "timeline":
        graphic = f"""
        <div class="timeline-layout">
          <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
          <h2 class="beat-head">{headline}</h2>
          <p class="beat-sub">{subtext}</p>
          <svg class="timeline-svg" viewBox="0 0 520 130">
            <line x1="70" y1="54" x2="450" y2="54" stroke="#e2e8f0" stroke-width="8" stroke-linecap="round"/>
            <line id="tl-line-{idx}" x1="70" y1="54" x2="450" y2="54" stroke="#10b981" stroke-width="8" stroke-dasharray="380" stroke-dashoffset="380" stroke-linecap="round"/>
            <g id="n1-{idx}"><circle cx="70" cy="54" r="22" fill="#059669"/><text x="70" y="61" text-anchor="middle" font-size="16" font-weight="800" fill="#fff">1</text><text x="70" y="106" text-anchor="middle" font-size="16" font-weight="700" fill="#475569">Start</text></g>
            <g id="n2-{idx}"><circle cx="260" cy="54" r="22" fill="#14b8a6"/><text x="260" y="61" text-anchor="middle" font-size="16" font-weight="800" fill="#fff">2</text><text x="260" y="106" text-anchor="middle" font-size="16" font-weight="700" fill="#475569">Weekly</text></g>
            <g id="n3-{idx}"><circle cx="450" cy="54" r="22" fill="#0f172a"/><text x="450" y="61" text-anchor="middle" font-size="16" font-weight="800" fill="#fff">3</text><text x="450" y="106" text-anchor="middle" font-size="16" font-weight="700" fill="#059669">Rank</text></g>
          </svg>
        </div>
        """
        tween = (
            f'tl.to("#tl-line-{idx}", {{ attr: {{ "stroke-dashoffset": 0 }}, duration: 0.75, ease: "power2.out" }}, __START__ + 0.12);'
            f'tl.fromTo(["#n1-{idx}", "#n2-{idx}", "#n3-{idx}"], {{ scale: 0.5, opacity: 0, transformOrigin: "center" }}, '
            f'{{ scale: 1, opacity: 1, duration: 0.35, stagger: 0.16, ease: "back.out(1.8)" }}, __START__ + 0.15);'
        )
        return graphic, tween

    if vtype == "stat":
        circumference = 339.29
        target_offset = round(circumference * (1 - val / 100.0), 2)
        graphic = f"""
        <div class="stat-layout">
          <svg class="ring-svg" viewBox="0 0 140 140">
            <circle cx="70" cy="70" r="62" fill="none" stroke="#d1fae5" stroke-width="2" stroke-dasharray="6 6"/>
            <circle cx="70" cy="70" r="54" fill="none" stroke="#e2e8f0" stroke-width="14"/>
            <circle id="ring-{idx}" cx="70" cy="70" r="54" fill="none" stroke="#10b981" stroke-width="14"
              stroke-linecap="round" stroke-dasharray="{circumference}" stroke-dashoffset="{circumference}"
              transform="rotate(-90 70 70)"/>
            <text id="ring-num-{idx}" x="70" y="77" text-anchor="middle" font-size="28" font-weight="900" fill="#0f172a">{val}%</text>
          </svg>
          <div class="stat-copy">
            <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
            <h2 class="beat-head">{headline}</h2>
            <p class="beat-sub">{subtext}</p>
          </div>
        </div>
        """
        tween = (
            f'tl.to("#ring-{idx}", {{ attr: {{ "stroke-dashoffset": {target_offset} }}, duration: 0.75, ease: "power3.out" }}, __START__ + 0.1);'
            f'tl.fromTo("#ring-num-{idx}", {{ scale: 0.7, opacity: 0, transformOrigin: "center" }}, {{ scale: 1, opacity: 1, duration: 0.45, ease: "back.out(1.7)" }}, __START__ + 0.2);'
        )
        return graphic, tween

    if vtype in ("bar_chart", "comparison"):
        b1, b2, b3 = max(25, val - 38), max(45, val - 16), val
        graphic = f"""
        <div class="chart-layout">
          <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
          <h2 class="beat-head">{headline}</h2>
          <p class="beat-sub">{subtext}</p>
          <div class="bars-grid">
            <div class="bar-col"><span id="bv1-{idx}" class="bar-num">{b1}%</span><div class="bar-track"><div id="b1-{idx}" class="bar-v muted-bar" style="height:{b1}%"></div></div><span>Avg</span></div>
            <div class="bar-col"><span id="bv2-{idx}" class="bar-num">{b2}%</span><div class="bar-track"><div id="b2-{idx}" class="bar-v teal-bar" style="height:{b2}%"></div></div><span>Focused</span></div>
            <div class="bar-col"><span id="bv3-{idx}" class="bar-num hi-num">{b3}%</span><div class="bar-track"><div id="b3-{idx}" class="bar-v em-bar" style="height:{b3}%"></div></div><span>Top 1%</span></div>
          </div>
        </div>
        """
        tween = (
            f'tl.fromTo(["#b1-{idx}", "#b2-{idx}", "#b3-{idx}"], {{ scaleY: 0, transformOrigin: "bottom center" }}, '
            f'{{ scaleY: 1, duration: 0.55, stagger: 0.1, ease: "back.out(1.4)" }}, __START__ + 0.1);'
            f'tl.fromTo(["#bv1-{idx}", "#bv2-{idx}", "#bv3-{idx}"], {{ y: 10, opacity: 0 }}, '
            f'{{ y: 0, opacity: 1, duration: 0.3, stagger: 0.1, ease: "power2.out" }}, __START__ + 0.35);'
        )
        return graphic, tween

    graphic = f"""
    <div class="check-layout">
      <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
      <h2 class="beat-head">{headline}</h2>
      <div id="chk-{idx}" class="check-item"><span id="chk-dot-{idx}" class="chk-dot">✓</span><span>{subtext}</span></div>
      <div class="metric-row">
        <div class="metric-track"><div id="bar-{idx}" class="metric-fill" style="width:{val}%"></div></div>
        <span class="metric-pct">{val}%</span>
      </div>
    </div>
    """
    tween = (
        f'tl.fromTo("#chk-{idx}", {{ x: -28, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.36, ease: "power3.out" }}, __START__ + 0.12);'
        f'tl.fromTo("#chk-dot-{idx}", {{ scale: 0, rotation: -45 }}, {{ scale: 1, rotation: 0, duration: 0.32, ease: "back.out(2)" }}, __START__ + 0.22);'
        f'tl.fromTo("#bar-{idx}", {{ scaleX: 0, transformOrigin: "left center" }}, {{ scaleX: 1, duration: 0.55, ease: "power2.out" }}, __START__ + 0.24);'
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
    """Create a 1080x1920 Mentskool HyperFrames project with progressive word captions & bold heading."""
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

    # Optional background music pre-ducked to 14% volume with 2s fade-out via FFmpeg
    bgm_html = ""
    bgm_raw = content.get("bgm_path")
    if bgm_raw and Path(bgm_raw).exists():
        bgm_dest = assets_dir / "bgm.wav"
        fade_start = max(duration - 2.0, 0.5)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(bgm_raw),
                "-t",
                f"{duration:.2f}",
                "-af",
                f"volume=0.14,afade=t=in:st=0:d=0.6,afade=t=out:st={fade_start:.2f}:d=2.0",
                str(bgm_dest),
            ],
            check=True,
            capture_output=True,
        )
        bgm_html = f'<audio id="bgm" src="assets/bgm.wav" class="clip" data-start="0" data-duration="{duration:.2f}" data-track-index="4"></audio>'

    # Optional transition whoosh SFX pre-trimmed to 0.55s at 22% volume
    has_sfx = False
    sfx_raw = content.get("sfx_path")
    if sfx_raw and Path(sfx_raw).exists():
        sfx_dest = assets_dir / "whoosh.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(sfx_raw),
                "-t",
                "0.55",
                "-af",
                "volume=0.22,afade=t=out:st=0.30:d=0.25",
                str(sfx_dest),
            ],
            check=True,
            capture_output=True,
        )
        has_sfx = True

    # Copy optional story/reference images into assets/
    copied_images: list[str] = []
    for i, img_p in enumerate(content.get("story_images") or []):
        src_p = Path(img_p)
        if src_p.exists():
            dest_name = f"story_{i}{src_p.suffix}"
            shutil.copy2(src_p, assets_dir / dest_name)
            copied_images.append(f"assets/{dest_name}")

    raw_beats = content.get("visual_beats") or [content.get("hook", "")]
    beats = [_normalize_beat(b, i) for i, b in enumerate(raw_beats)]
    for b in beats:
        if b.get("visual_type") == "image_card" and copied_images:
            img_i = int(b.get("image_idx", 0)) % len(copied_images)
            b["image_asset"] = copied_images[img_i]
        if b.get("visual_type") == "vs_matrix" and copied_images:
            if b.get("left_logo_idx") is not None:
                b["left_logo_asset"] = copied_images[int(b["left_logo_idx"]) % len(copied_images)]
            if b.get("right_logo_idx") is not None:
                b["right_logo_asset"] = copied_images[int(b["right_logo_idx"]) % len(copied_images)]
    exam_tag = html.escape(f"{content.get('exam', 'JEE / NEET')} • {content.get('segment', '2027')}")
    short_heading = html.escape(" ".join(str(content.get("topic", "JEE & NEET 2027")).split()[:7]))

    heading_dur = min(4.5, duration * 0.16)
    cta_dur = min(3.2, duration * 0.11)
    beats_window = max(duration - cta_dur, 4.0)
    per_beat = round(beats_window / max(len(beats), 1), 2)

    scene_html: list[str] = []
    tweens: list[str] = []

    tweens.append(f'tl.to("#orb-1", {{ x: 50, y: 70, scale: 1.12, duration: {duration:.2f}, ease: "sine.inOut" }}, 0);')
    tweens.append(f'tl.to("#orb-2", {{ x: -45, y: -55, scale: 1.1, duration: {duration:.2f}, ease: "sine.inOut" }}, 0);')

    is_dossier = content.get("style") == "dossier"
    ground_hex = "#f5efe2" if is_dossier else "#faf8f3"
    grid_css = (
        "background-image: radial-gradient(rgba(15, 23, 42, 0.14) 1.6px, transparent 1.6px); background-size: 22px 22px;"
        if is_dossier
        else "background-image: linear-gradient(to right, rgba(15, 23, 42, 0.035) 1px, transparent 1px), linear-gradient(to bottom, rgba(15, 23, 42, 0.035) 1px, transparent 1px); background-size: 64px 64px;"
    )
    card_border = "3px solid #0f172a; box-shadow: 8px 8px 0px #0f172a;" if is_dossier else "2px solid #e2e8f0; box-shadow: 0 24px 60px rgba(15, 23, 42, 0.08);"
    kicker_prefix = "DOSSIER FILE • " if is_dossier else ""

    # Bold, short animated Main Heading banner in opening seconds (0 -> 4.5s)
    scene_html.append(
        f"""
        <div id="main-heading" class="clip heading-wrap" data-start="0" data-duration="{heading_dur:.2f}" data-track-index="1">
          <div id="heading-in" class="heading-banner">
            <span class="heading-kicker">{kicker_prefix}{exam_tag}</span>
            <h1 class="heading-text">{short_heading}</h1>
          </div>
        </div>
        """
    )
    tweens.append(
        f"""
        tl.fromTo("#heading-in", {{ y: -24, opacity: 0, scale: 0.94 }}, {{ y: 0, opacity: 1, scale: 1, duration: 0.35, ease: "back.out(1.6)" }}, 0.04);
        tl.to("#heading-in", {{ y: -16, opacity: 0, duration: 0.25, ease: "power2.in" }}, {max(heading_dur - 0.28, 0.5):.2f});
        """
    )

    # Lower rounded motion-graphic cards (fast-paced ~3.5-4.5s each)
    for idx, beat in enumerate(beats):
        st = round(idx * per_beat, 2)
        dur = round(per_beat if idx < len(beats) - 1 else max(duration - cta_dur - st, 1.5), 2)
        inner_graphic, extra_tween = _render_visual_graphic(beat, idx)
        scene_html.append(
            f"""
            <div id="scene-beat-{idx}" class="clip scene-wrap" data-start="{st:.2f}" data-duration="{dur:.2f}" data-track-index="1">
              <div id="beat-inner-{idx}" class="card beat-card">
                <div class="beat-meta">
                  <span class="step-pill">{idx + 1:02d}</span>
                  <span class="exam-mini">{exam_tag}</span>
                </div>
                {inner_graphic}
              </div>
            </div>
            """
        )
        if has_sfx and idx > 0 and st + 0.55 < duration:
            scene_html.append(
                f'<audio id="sfx-{idx}" src="assets/whoosh.wav" class="clip" data-start="{st:.2f}" data-duration="0.55" data-track-index="5"></audio>'
            )
        enter_x = 34 if idx % 2 == 0 else -34
        enter_rot = 1.2 if idx % 2 == 0 else -1.2
        tweens.append(
            f"""
            tl.fromTo("#beat-inner-{idx}", {{ x: {enter_x}, y: 28, rotation: {enter_rot}, opacity: 0, scale: 0.96 }}, {{ x: 0, y: 0, rotation: 0, opacity: 1, scale: 1, duration: 0.34, ease: "back.out(1.4)" }}, {st:.2f});
            {extra_tween.replace("__START__", f"{st:.2f}")}
            tl.to("#beat-inner-{idx}", {{ y: -22, scale: 0.97, opacity: 0, duration: 0.2, ease: "power2.in" }}, {max(st + dur - 0.22, st + 0.4):.2f});
            """
        )

    # Mentskool CTA card at end
    cta_start = round(max(duration - cta_dur, 2.0), 2)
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
        f'tl.fromTo("#cta-inner", {{ y: 36, opacity: 0, scale: 0.95 }}, {{ y: 0, opacity: 1, scale: 1, duration: 0.34, ease: "back.out(1.5)" }}, {cta_start:.2f});'
    )

    # Progressive word-by-word reveal captions (exact Whisper word timestamps, ig-reel-1 / ig-reel-2 look)
    cap_html: list[str] = []
    emphasis_re = re.compile(r"^(JEE|NEET|IIT|IITians|IITian|AIIMS|PYQ|Mentskool|100%|99%|NCERT|\d+[+%a-zA-Z]*)$", re.IGNORECASE)
    for g_idx, grp in enumerate(caption_groups):
        g_start = max(0.0, float(grp["start"]))
        g_dur = round(max(float(grp["end"]) - g_start, 0.3), 2)
        word_spans: list[str] = []
        for w_idx, w in enumerate(grp["words"]):
            wid = f"w-{g_idx}-{w_idx}"
            is_emph = bool(emphasis_re.match(w["text"].strip(".,!?")))
            cls = "cap-w cap-emph" if is_emph else "cap-w"
            word_spans.append(f'<span id="{wid}" class="{cls}">{html.escape(w["text"])}</span>')
            w_time = round(max(float(w["start"]), g_start), 2)
            target_color = "#059669" if is_emph else "#0f172a"
            tweens.append(
                f'tl.fromTo("#{wid}", {{ opacity: 0.25, color: "#94a3b8", scale: 0.96 }}, '
                f'{{ opacity: 1, color: "{target_color}", scale: 1, duration: 0.1, ease: "back.out(1.6)" }}, {w_time:.2f});'
            )

        cap_html.append(
            f'<div id="cap-{g_idx}" class="clip cap-wrap" data-start="{g_start:.2f}" data-duration="{g_dur:.2f}" data-track-index="2">'
            f'<div class="cap-stage">{" ".join(word_spans)}</div></div>'
        )

    index_html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=1080, height=1920" />
  <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
  <style>
    :root {{
      --ground: {ground_hex}; --ink: #0f172a; --muted: #475569;
      --emerald: #10b981; --emerald-dark: #059669; --teal: #14b8a6; --soft: #ecfdf5;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{ width: 1080px; height: 1920px; overflow: hidden; background: var(--ground); font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; }}
    #root {{ position: relative; width: 100%; height: 100%; }}
    .bg-grid {{
      position: absolute; inset: 0;
      {grid_css}
    }}
    .orb {{ position: absolute; border-radius: 999px; opacity: 0.22; }}
    #orb-1 {{ width: 520px; height: 520px; top: 140px; left: -140px; background: radial-gradient(circle, var(--emerald) 0%, transparent 70%); }}
    #orb-2 {{ width: 480px; height: 480px; bottom: 220px; right: -120px; background: radial-gradient(circle, var(--teal) 0%, transparent 70%); }}
    .bg-watermark {{ position: absolute; inset: 0; {watermark_css} }}
    .top-brand {{
      position: absolute; top: 135px; left: 96px; right: 96px;
      display: flex; justify-content: space-between; align-items: center;
    }}
    .brand-logo {{ font-size: 36px; font-weight: 900; color: var(--ink); letter-spacing: -0.03em; }}
    .brand-logo span {{ color: var(--emerald-dark); }}
    .brand-tag {{ font-size: 23px; font-weight: 700; color: var(--emerald-dark); background: var(--soft); padding: 10px 22px; border-radius: 999px; border: 2px solid #a7f3d0; }}
    .heading-wrap {{ position: absolute; top: 230px; left: 96px; right: 96px; }}
    .heading-banner {{
      background: #ffffff; border: 2px solid #a7f3d0; border-radius: 26px; padding: 24px 32px;
      box-shadow: 0 14px 36px rgba(15, 23, 42, 0.07);
    }}
    .heading-kicker {{ display: inline-block; font-size: 20px; font-weight: 800; color: var(--emerald-dark); text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 8px; }}
    .heading-text {{ font-size: 46px; line-height: 1.15; font-weight: 900; color: var(--ink); letter-spacing: -0.03em; }}
    .cap-wrap {{
      position: absolute; top: 470px; left: 96px; right: 96px; height: 240px;
      display: flex; align-items: center; justify-content: center;
    }}
    .cap-stage {{
      text-align: center; font-size: 56px; line-height: 1.24; font-weight: 800; letter-spacing: -0.025em;
      display: flex; flex-wrap: wrap; justify-content: center; gap: 10px 14px;
    }}
    .cap-w {{ display: inline-block; color: #94a3b8; opacity: 0.25; }}
    .cap-emph {{ font-weight: 900; }}
    .scene-wrap {{
      position: absolute; top: 760px; left: 90px; right: 90px; height: 760px;
      display: flex; align-items: center; justify-content: center;
    }}
    .card {{
      width: 100%; background: rgba(255, 255, 255, 0.98); border-radius: 30px;
      padding: 46px 46px; {card_border}
    }}
    .badge {{
      display: inline-block; font-size: 23px; font-weight: 800; letter-spacing: 0.06em;
      color: var(--emerald-dark); background: var(--soft); padding: 10px 22px; border-radius: 999px; margin-bottom: 22px;
    }}
    .beat-meta {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px; }}
    .step-pill {{ font-size: 23px; font-weight: 800; color: #fff; background: var(--emerald-dark); padding: 8px 20px; border-radius: 999px; }}
    .exam-mini {{ font-size: 23px; font-weight: 700; color: var(--muted); }}
    .metric-tag {{ display: flex; align-items: center; gap: 10px; font-size: 21px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.08em; color: var(--emerald-dark); margin-bottom: 10px; }}
    .pulse-dot {{ width: 10px; height: 10px; border-radius: 999px; background: var(--emerald); display: inline-block; }}
    .bar-num {{ font-size: 22px; font-weight: 900; color: var(--muted); }}
    .hi-num {{ color: var(--emerald-dark); }}
    .beat-head {{ font-size: 44px; line-height: 1.15; font-weight: 800; color: var(--ink); margin-bottom: 14px; letter-spacing: -0.02em; }}
    .beat-sub {{ font-size: 32px; line-height: 1.3; font-weight: 600; color: var(--muted); }}
    .story-svg, .timeline-svg {{ width: 100%; height: auto; margin-top: 24px; display: block; }}
    .vs-grid {{ position: relative; display: grid; grid-template-columns: 1fr 1fr; gap: 22px; margin-top: 18px; }}
    .vs-badge {{ position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%); width: 52px; height: 52px; border-radius: 999px; background: #0f172a; color: #fff; font-size: 20px; font-weight: 900; display: flex; align-items: center; justify-content: center; border: 4px solid #fff; box-shadow: 0 8px 20px rgba(15, 23, 42, 0.2); z-index: 2; }}
    .sb-wrap {{ margin-top: 24px; display: flex; flex-direction: column; gap: 18px; }}
    .sb-top {{ display: flex; justify-content: space-between; font-size: 24px; font-weight: 800; color: var(--ink); margin-bottom: 8px; }}
    .sb-pct {{ color: var(--emerald-dark); }}
    .sb-track {{ width: 100%; height: 18px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }}
    .sb-fill {{ height: 100%; background: linear-gradient(90deg, var(--emerald), var(--teal)); border-radius: 999px; }}
    .vs-col {{ border-radius: 22px; padding: 20px 18px; }}
    .vs-left {{ background: #fef2f2; border: 2px solid #fecaca; }}
    .vs-right {{ background: #ecfdf5; border: 2px solid #6ee7b7; }}
    .vs-neutral-l {{ background: #f1f5f9; border: 2px solid #cbd5e1; }}
    .vs-neutral-r {{ background: #ecfdf5; border: 2px solid #6ee7b7; }}
    .vs-logo {{ width: 64px; height: 64px; object-fit: contain; border-radius: 999px; background: #ffffff; padding: 4px; display: block; margin: 0 auto 10px; border: 2px solid #e2e8f0; }}
    .vs-head {{ font-size: 24px; font-weight: 900; margin-bottom: 14px; text-align: center; }}
    .bad-head {{ color: #b91c1c; }}
    .good-head {{ color: #047857; }}
    .neutral-head {{ color: #0f172a; }}
    .vs-row {{ display: flex; align-items: center; gap: 10px; font-size: 22px; font-weight: 700; margin-bottom: 12px; line-height: 1.25; }}
    .bad-row {{ color: #7f1d1d; }}
    .good-row {{ color: #064e3b; }}
    .neutral-row {{ color: #1e293b; }}
    .photo-frame {{ width: 100%; height: 400px; border-radius: 22px; overflow: hidden; border: 2px solid #e2e8f0; margin-top: 12px; background: #f1f5f9; }}
    .photo-img {{ width: 100%; height: 100%; object-fit: cover; object-position: center 12%; display: block; }}
    .stat-layout {{ display: flex; align-items: center; gap: 34px; }}
    .ring-svg {{ width: 200px; height: 200px; flex-shrink: 0; }}
    .bars-grid {{ display: flex; align-items: flex-end; gap: 26px; height: 210px; margin-top: 28px; padding-top: 12px; }}
    .bar-col {{ flex: 1; height: 100%; display: flex; flex-direction: column; align-items: center; gap: 10px; font-size: 22px; font-weight: 700; color: var(--muted); }}
    .bar-track {{ width: 100%; flex: 1; background: #f1f5f9; border-radius: 16px; display: flex; align-items: flex-end; overflow: hidden; padding: 6px; }}
    .bar-v {{ width: 100%; border-radius: 12px; }}
    .muted-bar {{ background: #94a3b8; }}
    .teal-bar {{ background: var(--teal); }}
    .em-bar {{ background: linear-gradient(180deg, var(--emerald), var(--emerald-dark)); }}
    .check-item {{ display: flex; align-items: center; gap: 18px; background: var(--soft); padding: 20px 24px; border-radius: 20px; font-size: 30px; font-weight: 700; color: var(--ink); margin: 16px 0 24px; }}
    .chk-dot {{ width: 42px; height: 42px; border-radius: 999px; background: var(--emerald-dark); color: #fff; display: flex; align-items: center; justify-content: center; font-size: 24px; flex-shrink: 0; }}
    .metric-row {{ display: flex; align-items: center; gap: 18px; }}
    .metric-track {{ flex: 1; height: 16px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }}
    .metric-fill {{ height: 100%; background: linear-gradient(90deg, var(--emerald), var(--teal)); border-radius: 999px; }}
    .metric-pct {{ font-size: 23px; font-weight: 800; color: var(--emerald-dark); }}
    .cta-card {{ background: linear-gradient(135deg, #ecfdf5 0%, #f0fdfa 100%); border-color: #6ee7b7; }}
    .cta-title {{ font-size: 50px; line-height: 1.16; font-weight: 900; color: var(--ink); margin-bottom: 18px; }}
    .cta-sub {{ font-size: 30px; font-weight: 700; color: var(--emerald-dark); }}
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
    {bgm_html}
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
        status_cb("video_render", "running", "Transcribing word timestamps & building HyperFrames 9:16...")

    duration = get_wav_duration(wav_path)
    caption_groups = transcribe_word_groups(
        wav_path, ai_editing_dir, export_dir / "_captions", duration, clean_script=content.get("script", "")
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
