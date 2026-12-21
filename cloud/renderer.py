"""Cross-platform 9:16 HyperFrames renderer with Gemini TTS + edge-tts fallback and Whisper captions."""

from __future__ import annotations

import asyncio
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
from typing import Any

import edge_tts
from google import genai

CLOUD_DIR = Path(__file__).resolve().parent
ASSETS_ROOT = CLOUD_DIR / "assets"


def fix_caption_acronyms(word: str) -> str:
    """Restore proper spelling for JEE, NEET, Mentskool, IITians, PYQ, IIT, AIIMS, NCERT, NTA, CBSE."""
    cleaned = re.sub(r"\b(mentschool|ment\s*school|mentool|mentscool|mentskool)\b", "Mentskool", word, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(itns|iitians|i\s*i\s*tians|itians)\b", "IITians", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(itn|iitian|i\s*i\s*tian|itian)\b", "IITian", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(jee|gee)\b", "JEE", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b(neet|neat)\b", "NEET", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bpyqs?\b", lambda m: "PYQs" if m.group(0).lower().endswith("s") else "PYQ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\biits?\b", lambda m: "IITs" if m.group(0).lower().endswith("s") else "IIT", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\baiims\b", "AIIMS", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bncert\b", "NCERT", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bnta\b", "NTA", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bcbse\b", "CBSE", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bair\b", "AIR", cleaned, flags=re.IGNORECASE)
    return cleaned


def normalize_tts_pronunciation(text: str) -> str:
    """Ensure every exam acronym & symbol is spoken clearly in English + Hinglish TTS."""
    t = re.sub(r"\bMentskool\b", "Mentschool", text, flags=re.IGNORECASE)
    t = re.sub(r"\bJEE\b", "J E E", t)
    t = re.sub(r"\bNEET\b", "neet", t)
    t = re.sub(r"\bAIIMS\b", "Aims", t)
    t = re.sub(r"\bIITians\b", "I I Tians", t)
    t = re.sub(r"\bIITian\b", "I I Tian", t)
    t = re.sub(r"\bIITs\b", "I I Ts", t)
    t = re.sub(r"\bIIT\b", "I I T", t)
    t = re.sub(r"\bPYQs\b", "P Y Qs", t)
    t = re.sub(r"\bPYQ\b", "P Y Q", t)
    t = re.sub(r"\bNCERT\b", "N C E R T", t)
    t = re.sub(r"\bNTA\b", "N T A", t)
    t = re.sub(r"\bCBSE\b", "C B S E", t)
    t = t.replace("%", " percent").replace("&", " and ")
    return re.sub(r"\s+", " ", t).strip()


def get_wav_duration(wav_path: Path) -> float:
    """Return exact duration in seconds of a WAV file."""
    with wave.open(str(wav_path), "rb") as wf:
        return round(wf.getnframes() / float(wf.getframerate()), 2)


def _synthesize_gemini_tts(tts_text: str, out_wav: Path, model: str, voice: str) -> Path:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing")
    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta", "timeout": 60000})
    interaction = client.interactions.create(
        model=model,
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
                                "style": "energetic, warm Indian English and Hinglish mentor with crystal-clear pronunciation of every English and Hinglish word, crisp articulation, and natural pauses at commas",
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


async def _edge_tts_async(tts_text: str, out_mp3: Path, voice: str) -> None:
    communicate = edge_tts.Communicate(tts_text, voice=voice, rate="+6%")
    await communicate.save(str(out_mp3))


def _synthesize_edge_tts(tts_text: str, out_wav: Path, voice: str) -> Path:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp3 = out_wav.with_suffix(".mp3")
    asyncio.run(_edge_tts_async(tts_text, tmp_mp3, voice))
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(tmp_mp3), "-ar", "24000", "-ac", "1", str(out_wav)],
        check=True,
        capture_output=True,
    )
    tmp_mp3.unlink(missing_ok=True)
    return out_wav


def synthesize_tts_wav(tts_text: str, out_wav: Path, schedule_cfg: dict[str, Any]) -> tuple[Path, str]:
    """Generate WAV voiceover using Gemini TTS with automatic free edge-tts fallback."""
    tts_text = normalize_tts_pronunciation(tts_text)
    mode = schedule_cfg.get("tts_mode", "gemini_with_edge_fallback")
    gemini_model = schedule_cfg.get("gemini_tts_model", "gemini-3.8-flash-tts")
    gemini_voice = os.getenv("GEMINI_TTS_VOICE", schedule_cfg.get("gemini_tts_voice", "Kore"))
    edge_voice = schedule_cfg.get("edge_tts_voice", "en-IN-NeerjaNeural")

    if mode == "edge":
        _synthesize_edge_tts(tts_text, out_wav, edge_voice)
        return out_wav, f"edge-tts ({edge_voice})"

    try:
        _synthesize_gemini_tts(tts_text, out_wav, gemini_model, gemini_voice)
        return out_wav, f"{gemini_model} ({gemini_voice})"
    except Exception as exc:
        if mode == "gemini":
            raise
        print(f"[TTS] Gemini TTS failed ({exc}); falling back to free edge-tts ({edge_voice})...")
        _synthesize_edge_tts(tts_text, out_wav, edge_voice)
        return out_wav, f"edge-tts ({edge_voice})"


def transcribe_word_groups(
    wav_path: Path, duration: float, clean_script: str, whisper_model_name: str = "tiny"
) -> list[dict[str, Any]]:
    """Transcribe word timestamps via faster-whisper and anchor-lock clean script words onto them."""
    whisper_words: list[dict[str, Any]] = []
    try:
        from faster_whisper import WhisperModel

        model = WhisperModel(whisper_model_name, device="cpu", compute_type="int8")
        segments, _ = model.transcribe(str(wav_path), language="en", word_timestamps=True)
        for seg in segments:
            for w in getattr(seg, "words", None) or []:
                txt = str(getattr(w, "word", "")).strip()
                if txt:
                    whisper_words.append({"text": txt, "start": float(w.start), "end": float(w.end)})
    except Exception as exc:
        print(f"[Captions] Whisper alignment fallback to even spacing ({exc})")

    clean_words = [fix_caption_acronyms(w) for w in clean_script.split() if w.strip()]
    if clean_words and whisper_words:
        norm_clean = [re.sub(r"[^a-z0-9]", "", fix_caption_acronyms(w).lower()) for w in clean_words]
        norm_whisp = [re.sub(r"[^a-z0-9]", "", fix_caption_acronyms(w["text"]).lower()) for w in whisper_words]
        sm = difflib.SequenceMatcher(None, norm_clean, norm_whisp, autojunk=False)
        anchors: dict[int, tuple[float, float]] = {}
        for i, j, n in sm.get_matching_blocks():
            for k in range(n):
                anchors[i + k] = (whisper_words[j + k]["start"], whisper_words[j + k]["end"])

        words: list[dict[str, Any]] = []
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
        words = [{"text": fix_caption_acronyms(w["text"]), "start": w["start"], "end": w["end"]} for w in whisper_words]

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
    vtype = beat.get("visual_type", "stat")
    val = int(beat.get("metric_value", 75))
    label = html.escape(fix_caption_acronyms(str(beat.get("metric_label", "Focus"))))
    headline = html.escape(fix_caption_acronyms(str(beat.get("headline", ""))))
    subtext = html.escape(fix_caption_acronyms(str(beat.get("subtext", ""))))

    if vtype == "vs_matrix":
        left_title = html.escape(str(beat.get("left_title", "Offline Coaching")))
        right_title = html.escape(str(beat.get("right_title", "Online + Mentor")))
        left_pts = beat.get("left_points") or ["Rs 1.5L+ / year", "2 hrs daily travel", "100+ batch size"]
        right_pts = beat.get("right_points") or ["Flexible monthly", "Zero travel time", "1:1 weekly focus"]
        is_neutral = bool(beat.get("neutral_vs"))
        l_col_cls = "vs-col vs-neutral-l" if is_neutral else "vs-col vs-left"
        r_col_cls = "vs-col vs-neutral-r" if is_neutral else "vs-col vs-right"
        l_head_cls = "vs-head neutral-head" if is_neutral else "vs-head bad-head"
        l_sym = "•" if is_neutral else "✕"
        l_row_cls = "vs-row neutral-row" if is_neutral else "vs-row bad-row"
        l_items = "".join(f'<div id="vsl-{idx}-{ri}" class="{l_row_cls}"><span>{l_sym}</span>{html.escape(str(p))}</div>' for ri, p in enumerate(left_pts[:3]))
        r_items = "".join(f'<div id="vsr-{idx}-{ri}" class="vs-row good-row"><span>✓</span>{html.escape(str(p))}</div>' for ri, p in enumerate(right_pts[:3]))
        graphic = f"""
        <div class="story-layout">
          <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
          <h2 class="beat-head">{headline}</h2>
          <div class="vs-grid">
            <div id="vs-l-{idx}" class="{l_col_cls}"><div class="{l_head_cls}">{left_title}</div>{l_items}</div>
            <div id="vs-badge-{idx}" class="vs-badge">VS</div>
            <div id="vs-r-{idx}" class="{r_col_cls}"><div class="vs-head good-head">{right_title}</div>{r_items}</div>
          </div>
        </div>"""
        tween = (
            f'tl.fromTo("#vs-l-{idx}", {{ x: -28, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.32, ease: "power3.out" }}, __START__ + 0.08);'
            f'tl.fromTo("#vs-r-{idx}", {{ x: 28, opacity: 0, scale: 0.95 }}, {{ x: 0, opacity: 1, scale: 1, duration: 0.36, ease: "back.out(1.5)" }}, __START__ + 0.16);'
            f'tl.fromTo("#vs-badge-{idx}", {{ scale: 0, rotation: -20 }}, {{ scale: 1, rotation: 0, duration: 0.35, ease: "back.out(2)" }}, __START__ + 0.22);'
            f'tl.fromTo(["#vsl-{idx}-0", "#vsr-{idx}-0", "#vsl-{idx}-1", "#vsr-{idx}-1", "#vsl-{idx}-2", "#vsr-{idx}-2"], '
            f'{{ y: 10, opacity: 0 }}, {{ y: 0, opacity: 1, duration: 0.25, stagger: 0.12, ease: "power2.out" }}, __START__ + 0.28);'
        )
        return graphic, tween

    if vtype == "mcq_quiz":
        q_text = html.escape(fix_caption_acronyms(str(beat.get("question") or headline)))
        opts = beat.get("options") or ["A) Option 1", "B) Option 2", "C) Option 3", "D) Option 4"]
        c_idx = beat.get("correct_index")
        reveal = bool(beat.get("reveal_answer", False))
        opt_html: list[str] = []
        opt_ids: list[str] = []
        for oi, opt in enumerate(opts[:4]):
            oid = f"mcq-{idx}-{oi}"
            opt_ids.append(f'"#{oid}"')
            cls = "mcq-opt"
            badge = ""
            if reveal and c_idx is not None:
                if oi == int(c_idx):
                    cls = "mcq-opt mcq-right"
                    badge = '<span class="mcq-mark">✓</span>'
                else:
                    cls = "mcq-opt mcq-wrong"
                    badge = '<span class="mcq-mark">✕</span>'
            opt_html.append(
                f'<div id="{oid}" class="{cls}"><span>{html.escape(fix_caption_acronyms(str(opt)))}</span>{badge}</div>'
            )
        graphic = f"""
        <div class="story-layout">
          <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
          <h2 class="mcq-q">{q_text}</h2>
          <div class="mcq-grid">{"".join(opt_html)}</div>
          <p class="beat-sub" style="margin-top:14px; font-size:26px;">{subtext}</p>
        </div>"""
        tween = (
            f'tl.fromTo([{", ".join(opt_ids)}], {{ y: 16, opacity: 0, scale: 0.96 }}, '
            f'{{ y: 0, opacity: 1, scale: 1, duration: 0.28, stagger: 0.1, ease: "back.out(1.5)" }}, __START__ + 0.12);'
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
        </div>"""
        tween = f'tl.fromTo("#photo-{idx}", {{ scale: 1.0, transformOrigin: "center top" }}, {{ scale: 1.06, duration: 4.5, ease: "sine.inOut" }}, __START__);'
        return graphic, tween

    if vtype == "score_bars":
        items = beat.get("bars") or [{"name": "NCERT Core", "pct": 85}, {"name": "PYQ Patterns", "pct": 78}, {"name": "Extra Books", "pct": 30}]
        rows_html, bar_ids = [], []
        for bi, it in enumerate(items[:3]):
            bname = html.escape(str(it.get("name", f"Item {bi+1}")))
            bpct = int(it.get("pct", 70))
            bid = f"sb-{idx}-{bi}"
            bar_ids.append(f'"#{bid}"')
            rows_html.append(f'<div class="sb-row"><div class="sb-top"><span>{bname}</span><span class="sb-pct">{bpct}%</span></div><div class="sb-track"><div id="{bid}" class="sb-fill" style="width:{bpct}%"></div></div></div>')
        graphic = f'<div class="story-layout"><div class="metric-tag"><span class="pulse-dot"></span>{label}</div><h2 class="beat-head">{headline}</h2><p class="beat-sub">{subtext}</p><div class="sb-wrap">{"".join(rows_html)}</div></div>'
        tween = f'tl.fromTo([{", ".join(bar_ids)}], {{ scaleX: 0, transformOrigin: "left center" }}, {{ scaleX: 1, duration: 0.6, stagger: 0.16, ease: "power3.out" }}, __START__ + 0.15);'
        return graphic, tween

    if vtype == "story_scene":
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
            <g id="bulb-{idx}"><circle cx="260" cy="40" r="18" fill="#fef3c7" stroke="#f59e0b" stroke-width="3"/><text x="260" y="47" text-anchor="middle" font-size="20">💡</text></g>
            <path id="arc-{idx}" d="M 185 84 Q 260 36 335 84" fill="none" stroke="#10b981" stroke-width="4" stroke-dasharray="220" stroke-dashoffset="220" stroke-linecap="round"/>
            <g id="men-{idx}">
              <circle cx="390" cy="58" r="20" fill="#ecfdf5" stroke="#059669" stroke-width="5"/>
              <line x1="390" y1="78" x2="390" y2="130" stroke="#059669" stroke-width="5" stroke-linecap="round"/>
              <line id="men-arm-{idx}" x1="390" y1="98" x2="350" y2="86" stroke="#059669" stroke-width="5" stroke-linecap="round"/>
              <line x1="390" y1="98" x2="424" y2="116" stroke="#059669" stroke-width="5" stroke-linecap="round"/>
              <line x1="390" y1="130" x2="370" y2="166" stroke="#059669" stroke-width="5" stroke-linecap="round"/>
              <line x1="390" y1="130" x2="410" y2="166" stroke="#059669" stroke-width="5" stroke-linecap="round"/>
              <rect x="342" y="16" width="96" height="22" rx="11" fill="#059669"/><text x="390" y="31" text-anchor="middle" font-size="11" font-weight="800" fill="#ffffff">MENTOR</text>
            </g>
          </svg>
        </div>"""
        tween = (
            f'tl.fromTo("#stu-{idx}", {{ x: -24, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.35, ease: "back.out(1.4)" }}, __START__ + 0.08);'
            f'tl.fromTo("#men-{idx}", {{ x: 24, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.35, ease: "back.out(1.4)" }}, __START__ + 0.14);'
            f'tl.to("#arc-{idx}", {{ attr: {{ "stroke-dashoffset": 0 }}, duration: 0.6, ease: "power2.out" }}, __START__ + 0.22);'
            f'tl.fromTo("#bulb-{idx}", {{ scale: 0, y: 14, opacity: 0, transformOrigin: "center" }}, {{ scale: 1, y: 0, opacity: 1, duration: 0.4, ease: "back.out(2)" }}, __START__ + 0.45);'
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
        </div>"""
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
            <g id="sc-bad-{idx}"><rect x="20" y="20" width="220" height="120" rx="22" fill="#fef2f2" stroke="#fca5a5" stroke-width="3"/><text x="130" y="64" text-anchor="middle" font-size="22" font-weight="900" fill="#dc2626">✕ Random</text><text x="130" y="98" text-anchor="middle" font-size="15" font-weight="700" fill="#7f1d1d">Low retention</text></g>
            <g id="sc-good-{idx}"><rect x="280" y="20" width="220" height="120" rx="22" fill="#ecfdf5" stroke="#10b981" stroke-width="3"/><text x="390" y="64" text-anchor="middle" font-size="22" font-weight="900" fill="#059669">✓ Structured</text><text x="390" y="98" text-anchor="middle" font-size="15" font-weight="700" fill="#064e3b">Top 1% system</text></g>
          </svg>
        </div>"""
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
        </div>"""
        tween = f'tl.fromTo(["#fn-1-{idx}", "#fn-2-{idx}", "#fn-3-{idx}"], {{ y: -14, opacity: 0, scaleX: 0.85, transformOrigin: "center" }}, {{ y: 0, opacity: 1, scaleX: 1, duration: 0.36, stagger: 0.14, ease: "back.out(1.5)" }}, __START__ + 0.12);'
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
        </div>"""
        tween = (
            f'tl.to("#tl-line-{idx}", {{ attr: {{ "stroke-dashoffset": 0 }}, duration: 0.75, ease: "power2.out" }}, __START__ + 0.12);'
            f'tl.fromTo(["#n1-{idx}", "#n2-{idx}", "#n3-{idx}"], {{ scale: 0.5, opacity: 0, transformOrigin: "center" }}, {{ scale: 1, opacity: 1, duration: 0.35, stagger: 0.16, ease: "back.out(1.8)" }}, __START__ + 0.15);'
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
            <circle id="ring-{idx}" cx="70" cy="70" r="54" fill="none" stroke="#10b981" stroke-width="14" stroke-linecap="round" stroke-dasharray="{circumference}" stroke-dashoffset="{circumference}" transform="rotate(-90 70 70)"/>
            <text id="ring-num-{idx}" x="70" y="77" text-anchor="middle" font-size="28" font-weight="900" fill="#0f172a">{val}%</text>
          </svg>
          <div class="stat-copy"><div class="metric-tag"><span class="pulse-dot"></span>{label}</div><h2 class="beat-head">{headline}</h2><p class="beat-sub">{subtext}</p></div>
        </div>"""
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
        </div>"""
        tween = (
            f'tl.fromTo(["#b1-{idx}", "#b2-{idx}", "#b3-{idx}"], {{ scaleY: 0, transformOrigin: "bottom center" }}, {{ scaleY: 1, duration: 0.55, stagger: 0.1, ease: "back.out(1.4)" }}, __START__ + 0.1);'
            f'tl.fromTo(["#bv1-{idx}", "#bv2-{idx}", "#bv3-{idx}"], {{ y: 10, opacity: 0 }}, {{ y: 0, opacity: 1, duration: 0.3, stagger: 0.1, ease: "power2.out" }}, __START__ + 0.35);'
        )
        return graphic, tween

    graphic = f"""
    <div class="check-layout">
      <div class="metric-tag"><span class="pulse-dot"></span>{label}</div>
      <h2 class="beat-head">{headline}</h2>
      <div id="chk-{idx}" class="check-item"><span id="chk-dot-{idx}" class="chk-dot">✓</span><span>{subtext}</span></div>
      <div class="metric-row"><div class="metric-track"><div id="bar-{idx}" class="metric-fill" style="width:{val}%"></div></div><span class="metric-pct">{val}%</span></div>
    </div>"""
    tween = (
        f'tl.fromTo("#chk-{idx}", {{ x: -28, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.36, ease: "power3.out" }}, __START__ + 0.12);'
        f'tl.fromTo("#chk-dot-{idx}", {{ scale: 0, rotation: -45 }}, {{ scale: 1, rotation: 0, duration: 0.32, ease: "back.out(2)" }}, __START__ + 0.22);'
        f'tl.fromTo("#bar-{idx}", {{ scaleX: 0, transformOrigin: "left center" }}, {{ scaleX: 1, duration: 0.55, ease: "power2.out" }}, __START__ + 0.24);'
    )
    return graphic, tween


def _pick_watermark(exam: str, assets_dir: Path) -> str:
    bg_dir = ASSETS_ROOT / "backgrounds"
    if not bg_dir.exists():
        return ""
    exam_val = exam.strip().lower()
    cat = "jee" if ("jee" in exam_val and "neet" not in exam_val and exam_val != "both") else ("neet" if ("neet" in exam_val and "jee" not in exam_val and exam_val != "both") else "both")
    candidates = sorted(p for p in bg_dir.iterdir() if p.is_file() and p.name.startswith(f"{cat}_") and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"})
    if not candidates:
        candidates = sorted(p for p in bg_dir.iterdir() if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"})
    if not candidates:
        return ""
    try:
        import db

        idx = db.next_bg_index(len(candidates))
    except Exception:
        idx = 0
    wm_src = candidates[idx % len(candidates)]
    shutil.copy2(wm_src, assets_dir / f"bg{wm_src.suffix}")
    return f'<img id="bg-wm-img" src="assets/bg{wm_src.suffix}" alt="" />'


def _build_hyperframes_project(
    build_dir: Path, wav_path: Path, duration: float, content: dict[str, Any], caption_groups: list[dict[str, Any]]
) -> None:
    if build_dir.exists():
        shutil.rmtree(build_dir)
    assets_dir = build_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(wav_path, assets_dir / "vo.wav")

    wm_html = _pick_watermark(str(content.get("exam", "Both")), assets_dir)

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

    bgm_html = ""
    music_dir = ASSETS_ROOT / "music"
    music_files = sorted(music_dir.glob("*.mp3")) if music_dir.exists() else []
    if music_files:
        import random

        mood = str(content.get("mood", "inspiring")).strip().lower()
        catalog_path = music_dir / "catalog.json"
        mood_candidates: list[Path] = []
        if catalog_path.exists():
            try:
                catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
                mood_candidates = [music_dir / name for name in catalog.get(mood, []) if (music_dir / name).exists()]
            except Exception:
                mood_candidates = []
        bgm_src = random.choice(mood_candidates or music_files)
        print(f"[Audio] Selected BGM ({mood}): {bgm_src.name}")
        bgm_dest = assets_dir / "bgm.wav"
        fade_start = max(duration - 2.0, 0.5)
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(bgm_src), "-t", f"{duration:.2f}", "-af", f"volume=0.14,afade=t=in:st=0:d=0.6,afade=t=out:st={fade_start:.2f}:d=2.0", str(bgm_dest)],
            check=True,
            capture_output=True,
        )
        bgm_html = f'<audio id="bgm" src="assets/bgm.wav" class="clip" data-start="0" data-duration="{duration:.2f}" data-track-index="4"></audio>'

    has_sfx = False
    sfx_files = sorted(p for p in (ASSETS_ROOT / "sfx").iterdir() if p.is_file() and p.suffix.lower() in {".mp3", ".ogg", ".wav"}) if (ASSETS_ROOT / "sfx").exists() else []
    if sfx_files:
        import random

        sfx_src = random.choice(sfx_files)
        sfx_dest = assets_dir / "whoosh.wav"
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(sfx_src), "-t", "0.55", "-af", "volume=0.22,afade=t=out:st=0.30:d=0.25", str(sfx_dest)],
            check=True,
            capture_output=True,
        )
        has_sfx = True

    copied_images: list[str] = []
    for i, img_p in enumerate(content.get("story_images") or []):
        src_p = Path(img_p)
        if src_p.exists():
            dest_name = f"story_{i}{src_p.suffix}"
            shutil.copy2(src_p, assets_dir / dest_name)
            copied_images.append(f"assets/{dest_name}")

    raw_beats = content.get("visual_beats") or [content.get("hook", "")]
    beats = [_normalize_beat(b, i) for i, b in enumerate(raw_beats)]
    img_ptr = 0
    for b in beats:
        if b.get("visual_type") == "image_card" and copied_images:
            b["image_asset"] = copied_images[img_ptr % len(copied_images)]
            img_ptr += 1
        elif b.get("visual_type") == "image_card" and not copied_images:
            b["visual_type"] = "story_scene"
    exam_tag = html.escape(f"{content.get('exam', 'JEE / NEET')} • {content.get('segment', '2027')}")
    short_heading = html.escape(" ".join(str(content.get("topic", "JEE & NEET 2027")).split()[:7]))

    heading_dur = min(4.5, duration * 0.16)
    cta_dur = min(3.2, duration * 0.11)
    beats_window = max(duration - cta_dur, 4.0)
    per_beat = round(beats_window / max(len(beats), 1), 2)

    scene_html: list[str] = []
    tweens: list[str] = [
        f'tl.to("#orb-1", {{ x: 50, y: 70, scale: 1.12, duration: {duration:.2f}, ease: "sine.inOut" }}, 0);',
        f'tl.to("#orb-2", {{ x: -45, y: -55, scale: 1.1, duration: {duration:.2f}, ease: "sine.inOut" }}, 0);',
    ]
    if wm_html:
        tweens.append(f'tl.fromTo("#bg-wm-img", {{ scale: 1.06, x: -24, y: -14 }}, {{ scale: 1.18, x: 24, y: 14, duration: {duration:.2f}, ease: "sine.inOut" }}, 0);')

    is_dossier = content.get("style") == "dossier"
    ground_hex = "#f5efe2" if is_dossier else "#faf8f3"
    grid_css = (
        "background-image: radial-gradient(rgba(15, 23, 42, 0.14) 1.6px, transparent 1.6px); background-size: 22px 22px;"
        if is_dossier
        else "background-image: linear-gradient(to right, rgba(15, 23, 42, 0.035) 1px, transparent 1px), linear-gradient(to bottom, rgba(15, 23, 42, 0.035) 1px, transparent 1px); background-size: 64px 64px;"
    )
    card_border = (
        "border: 3px solid #0f172a; box-shadow: 8px 8px 0px #0f172a;"
        if is_dossier
        else "border: 2px solid #e2e8f0; box-shadow: 0 24px 60px rgba(15, 23, 42, 0.08);"
    )
    kicker_prefix = "DOSSIER • " if is_dossier else ""

    scene_html.append(
        f'<div id="main-heading" class="clip heading-wrap" data-start="0" data-duration="{heading_dur:.2f}" data-track-index="1">'
        f'<div id="heading-in" class="heading-banner"><span class="heading-kicker">{kicker_prefix}{exam_tag}</span><h1 class="heading-text">{short_heading}</h1></div></div>'
    )
    tweens.append(
        f'tl.fromTo("#heading-in", {{ y: -24, opacity: 0, scale: 0.94 }}, {{ y: 0, opacity: 1, scale: 1, duration: 0.35, ease: "back.out(1.6)" }}, 0.04);'
        f'tl.to("#heading-in", {{ y: -16, opacity: 0, duration: 0.25, ease: "power2.in" }}, {max(heading_dur - 0.28, 0.5):.2f});'
    )

    for idx, beat in enumerate(beats):
        st = round(idx * per_beat, 2)
        dur = round(per_beat if idx < len(beats) - 1 else max(duration - cta_dur - st, 1.5), 2)
        inner_graphic, extra_tween = _render_visual_graphic(beat, idx)
        scene_html.append(
            f'<div id="scene-beat-{idx}" class="clip scene-wrap" data-start="{st:.2f}" data-duration="{dur:.2f}" data-track-index="1">'
            f'<div id="beat-inner-{idx}" class="card beat-card"><div class="beat-meta"><span class="step-pill">{idx + 1:02d}</span><span class="exam-mini">{exam_tag}</span></div>{inner_graphic}</div></div>'
        )
        if has_sfx and idx > 0 and st + 0.55 < duration:
            scene_html.append(f'<audio id="sfx-{idx}" src="assets/whoosh.wav" class="clip" data-start="{st:.2f}" data-duration="0.55" data-track-index="5"></audio>')
        enter_x = 34 if idx % 2 == 0 else -34
        enter_rot = 1.2 if idx % 2 == 0 else -1.2
        tweens.append(
            f'tl.fromTo("#beat-inner-{idx}", {{ x: {enter_x}, y: 28, rotation: {enter_rot}, opacity: 0, scale: 0.96 }}, {{ x: 0, y: 0, rotation: 0, opacity: 1, scale: 1, duration: 0.34, ease: "back.out(1.4)" }}, {st:.2f});'
            f'{extra_tween.replace("__START__", f"{st:.2f}")}'
            f'tl.to("#beat-inner-{idx}", {{ y: -22, scale: 0.97, opacity: 0, duration: 0.2, ease: "power2.in" }}, {max(st + dur - 0.22, st + 0.4):.2f});'
        )

    cta_start = round(max(duration - cta_dur, 2.0), 2)
    scene_html.append(
        f'<div id="scene-cta" class="clip scene-wrap" data-start="{cta_start:.2f}" data-duration="{max(duration - cta_start, 1.0):.2f}" data-track-index="1">'
        f'<div id="cta-inner" class="card cta-card"><div class="badge">MENTSKOOL.COM</div><h2 class="cta-title">1:1 Mentorship from IIT &amp; AIIMS Rankers</h2><p class="cta-sub">Monthly cohorts • Weekly goals • Cancel anytime</p></div></div>'
    )
    tweens.append(f'tl.fromTo("#cta-inner", {{ y: 36, opacity: 0, scale: 0.95 }}, {{ y: 0, opacity: 1, scale: 1, duration: 0.34, ease: "back.out(1.5)" }}, {cta_start:.2f});')

    cap_html: list[str] = []
    emphasis_re = re.compile(r"^(JEE|NEET|IIT|IITians|IITian|AIIMS|PYQ|Mentskool|100%|99%|NCERT|\d+[+%a-zA-Z]*)$", re.IGNORECASE)
    prev_end = 0.0
    for grp in caption_groups:
        s_val = max(prev_end + 0.04 if prev_end > 0 else 0.0, float(grp["start"]))
        e_val = max(s_val + 0.12, float(grp["end"]))
        grp["start"], grp["end"] = round(s_val, 2), round(e_val, 2)
        prev_end = grp["end"]

    for g_idx, grp in enumerate(caption_groups):
        g_start = max(0.0, float(grp["start"]))
        g_end = float(grp["end"])
        if g_idx + 1 < len(caption_groups):
            next_start = max(0.0, float(caption_groups[g_idx + 1]["start"]))
            g_end = min(g_end, max(g_start + 0.12, next_start - 0.04))
        g_dur = round(max(g_end - g_start, 0.12), 2)
        word_spans: list[str] = []
        for w_idx, w in enumerate(grp["words"]):
            wid = f"w-{g_idx}-{w_idx}"
            is_emph = bool(emphasis_re.match(w["text"].strip(".,!?")))
            cls = "cap-w cap-emph" if is_emph else "cap-w"
            word_spans.append(f'<span id="{wid}" class="{cls}">{html.escape(w["text"])}</span>')
            w_time = round(max(float(w["start"]), g_start), 2)
            target_color = "#059669" if is_emph else "#0f172a"
            tweens.append(f'tl.fromTo("#{wid}", {{ opacity: 0.25, color: "#94a3b8", scale: 0.96 }}, {{ opacity: 1, color: "{target_color}", scale: 1, duration: 0.1, ease: "back.out(1.6)" }}, {w_time:.2f});')
        cap_html.append(f'<div id="cap-{g_idx}" class="clip cap-wrap" data-start="{g_start:.2f}" data-duration="{g_dur:.2f}" data-track-index="2"><div class="cap-stage">{" ".join(word_spans)}</div></div>')

    index_html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=1080, height=1920" />
  <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
  <style>
    :root {{ --ground: {ground_hex}; --ink: #0f172a; --muted: #475569; --emerald: #10b981; --emerald-dark: #059669; --teal: #14b8a6; --soft: #ecfdf5; }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{ width: 1080px; height: 1920px; overflow: hidden; background: var(--ground); font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; }}
    #root {{ position: relative; width: 100%; height: 100%; }}
    .bg-grid {{ position: absolute; inset: 0; {grid_css} }}
    .orb {{ position: absolute; border-radius: 999px; opacity: 0.22; }}
    #orb-1 {{ width: 520px; height: 520px; top: 140px; left: -140px; background: radial-gradient(circle, var(--emerald) 0%, transparent 70%); }}
    #orb-2 {{ width: 480px; height: 480px; bottom: 220px; right: -120px; background: radial-gradient(circle, var(--teal) 0%, transparent 70%); }}
    .bg-watermark {{ position: absolute; inset: 0; overflow: hidden; pointer-events: none; }}
    #bg-wm-img {{ width: 100%; height: 100%; object-fit: cover; opacity: 0.14; }}
    .top-brand {{ position: absolute; top: 135px; left: 96px; right: 96px; display: flex; justify-content: space-between; align-items: center; }}
    .brand-logo {{ font-size: 36px; font-weight: 900; color: var(--ink); letter-spacing: -0.03em; }}
    .brand-logo span {{ color: var(--emerald-dark); }}
    .brand-tag {{ font-size: 23px; font-weight: 700; color: var(--emerald-dark); background: var(--soft); padding: 10px 22px; border-radius: 999px; border: 2px solid #a7f3d0; }}
    .heading-wrap {{ position: absolute; top: 230px; left: 96px; right: 96px; }}
    .heading-banner {{ background: #ffffff; border: 2px solid #a7f3d0; border-radius: 26px; padding: 24px 32px; box-shadow: 0 14px 36px rgba(15, 23, 42, 0.07); }}
    .heading-kicker {{ display: inline-block; font-size: 20px; font-weight: 800; color: var(--emerald-dark); text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 8px; }}
    .heading-text {{ font-size: 46px; line-height: 1.15; font-weight: 900; color: var(--ink); letter-spacing: -0.03em; }}
    .cap-wrap {{ position: absolute; top: 470px; left: 96px; right: 96px; height: 240px; display: flex; align-items: center; justify-content: center; }}
    .cap-stage {{ text-align: center; font-size: 56px; line-height: 1.24; font-weight: 800; letter-spacing: -0.025em; display: flex; flex-wrap: wrap; justify-content: center; gap: 10px 14px; }}
    .cap-w {{ display: inline-block; color: #94a3b8; opacity: 0.25; }}
    .cap-emph {{ font-weight: 900; }}
    .scene-wrap {{ position: absolute; top: 760px; left: 90px; right: 90px; height: 760px; display: flex; align-items: center; justify-content: center; }}
    .card {{ width: 100%; background: rgba(255, 255, 255, 0.98); border-radius: 30px; padding: 46px 46px; {card_border} }}
    .photo-frame {{ width: 100%; height: 390px; border-radius: 22px; overflow: hidden; border: 2px solid #e2e8f0; margin-top: 12px; background: #f1f5f9; }}
    .photo-img {{ width: 100%; height: 100%; object-fit: cover; object-position: center 20%; display: block; }}
    .mcq-q {{ font-size: 36px; line-height: 1.22; font-weight: 900; color: var(--ink); margin-bottom: 18px; letter-spacing: -0.02em; }}
    .mcq-grid {{ display: flex; flex-direction: column; gap: 12px; }}
    .mcq-opt {{ display: flex; justify-content: space-between; align-items: center; padding: 16px 22px; border-radius: 16px; border: 2px solid #cbd5e1; background: #f8fafc; font-size: 26px; font-weight: 700; color: var(--ink); }}
    .mcq-right {{ border-color: #10b981; background: #ecfdf5; color: #064e3b; font-weight: 900; }}
    .mcq-wrong {{ border-color: #fca5a5; background: #fef2f2; color: #991b1b; opacity: 0.85; }}
    .mcq-mark {{ font-size: 26px; font-weight: 900; margin-left: 12px; }}
    .badge {{ display: inline-block; font-size: 23px; font-weight: 800; letter-spacing: 0.06em; color: var(--emerald-dark); background: var(--soft); padding: 10px 22px; border-radius: 999px; margin-bottom: 22px; }}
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
    .vs-head {{ font-size: 24px; font-weight: 900; margin-bottom: 14px; text-align: center; }}
    .bad-head {{ color: #b91c1c; }} .good-head {{ color: #047857; }} .neutral-head {{ color: #0f172a; }}
    .vs-row {{ display: flex; align-items: center; gap: 10px; font-size: 22px; font-weight: 700; margin-bottom: 12px; line-height: 1.25; }}
    .bad-row {{ color: #7f1d1d; }} .good-row {{ color: #064e3b; }} .neutral-row {{ color: #1e293b; }}
    .stat-layout {{ display: flex; align-items: center; gap: 34px; }}
    .ring-svg {{ width: 200px; height: 200px; flex-shrink: 0; }}
    .bars-grid {{ display: flex; align-items: flex-end; gap: 26px; height: 210px; margin-top: 28px; padding-top: 12px; }}
    .bar-col {{ flex: 1; height: 100%; display: flex; flex-direction: column; align-items: center; gap: 10px; font-size: 22px; font-weight: 700; color: var(--muted); }}
    .bar-track {{ width: 100%; flex: 1; background: #f1f5f9; border-radius: 16px; display: flex; align-items: flex-end; overflow: hidden; padding: 6px; }}
    .bar-v {{ width: 100%; border-radius: 12px; }}
    .muted-bar {{ background: #94a3b8; }} .teal-bar {{ background: var(--teal); }} .em-bar {{ background: linear-gradient(180deg, var(--emerald), var(--emerald-dark)); }}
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
    <div id="bg-wm" class="clip bg-watermark" data-start="0" data-duration="{duration:.2f}" data-track-index="0">{wm_html}</div>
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


def _resolve_hyperframes_cmd(build_dir: Path, output_path: Path) -> list[str]:
    env_bin = os.getenv("HYPERFRAMES_BIN")
    if env_bin:
        return [env_bin, "render", str(build_dir), "-o", str(output_path), "--fps", "30"]

    local_bin = CLOUD_DIR / "node_modules" / ".bin" / ("hyperframes.cmd" if os.name == "nt" else "hyperframes")
    if local_bin.exists():
        return [str(local_bin), "render", str(build_dir), "-o", str(output_path), "--fps", "30"]

    win_skill_cli = Path(r"C:\Users\dipes\.gemini\config\skills\hyperframes\scripts\plugin-cli.mjs")
    if win_skill_cli.exists():
        return ["node", str(win_skill_cli), "render", str(build_dir), "-o", str(output_path), "--fps", "30"]

    npx_bin = "npx.cmd" if os.name == "nt" else "npx"
    return [npx_bin, "--yes", "hyperframes", "render", str(build_dir), "-o", str(output_path), "--fps", "30"]


def render_cloud_video(
    output_path: Path, content: dict[str, Any], work_dir: Path, schedule_cfg: dict[str, Any]
) -> tuple[Path, str, float]:
    """Synthesize TTS, align captions, build HyperFrames 9:16 project, and render MP4."""
    work_dir.mkdir(parents=True, exist_ok=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    wav_path = work_dir / "vo.wav"
    _, tts_engine = synthesize_tts_wav(content["tts_script"], wav_path, schedule_cfg)
    duration = get_wav_duration(wav_path)

    caption_groups = transcribe_word_groups(
        wav_path,
        duration,
        clean_script=content.get("script", ""),
        whisper_model_name=schedule_cfg.get("whisper_model", "tiny"),
    )

    build_dir = work_dir / "hf_project"
    _build_hyperframes_project(build_dir, wav_path, duration, content, caption_groups)

    cmd = _resolve_hyperframes_cmd(build_dir, output_path)
    subprocess.run(cmd, check=True)
    return output_path, tts_engine, duration
