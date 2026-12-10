# Mentskool Video Automation — Standing Rules

These rules apply to **every** Mentskool (`mentskool.com`) video generated in `D:\Automation Workflow`:

1. **Brand & Positioning:** Always use **Mentskool** (never `MenTool`). Mentskool is a 1:1 mentorship platform for JEE Main, JEE Advanced, and NEET-UG aspirants (Class 11, Class 12+Boards, Droppers) with IIT & AIIMS mentors, monthly cohorts, and flexible month-to-month plans.
2. **Real Date Awareness:** Always inject `CURRENT DATE` (`datetime.now()`) into prompts. Never reference past months as upcoming.
3. **Script & Voiceover:**
   - Mix simple, conversational English and natural Hinglish (Roman script, NEVER Urdu/Arabic/Devanagari). No AI buzzwords or tough vocabulary.
   - Female mentor voice (`GEMINI_TTS_VOICE=Kore`, `gemini-3.8-flash-tts`).
   - Phonetic `tts_script` normalization: `JEE` → `jee`, `NEET` → `neet`, `AIIMS` → `Aims`, `PYQ` → `P Y Q`, `Mentskool` → `Mentschool`, `IITians` → `I I Tians`.
4. **Captions (Reference Style: `ig-reel-1` / `ig-reel-2`):**
   - Run `transcribe.py` with `--language en` to get **exact per-word Whisper timestamps** in Roman script.
   - Always normalize Whisper homophones in captions & cards (`neat` → `NEET`, `jee`/`gee` → `JEE`, `mentschool`/`ment school` → `Mentskool`, `itns`/`iitians` → `IITians`, `pyq` → `PYQ`, `iit` → `IIT`, `aiims` → `AIIMS`).
   - Render **progressive word-by-word reveal** (upcoming words dimmed, active/spoken words snap to `#0f172a` or bold `#059669` Mentskool Emerald at each word's exact `start` timestamp)—no clunky black pill box, zero audio-caption drift.
5. **Bold Animated Main Heading:**
   - Show a short, bold, animated heading banner (e.g., `JEE 2027 • ...` or `NEET 2027 • ...`) during the opening seconds so viewers immediately know what the video is about.
6. **High-Pacing Visuals:**
   - Warm light-cream canvas (`#FAF8F3`), Mentskool Emerald (`#10b981` / `#059669`) & Teal (`#14b8a6`).
   - Fast scene changes (~3–4s per beat) with animated SVG ring gauges, bar charts, checklists, and safe Instagram/Shorts margins.
7. **YouTube SEO:**
   - Title `<= 100` chars with `#Shorts`.
   - Rich keyword-focused description (`~3,000–4,200` chars, safely under YouTube's 5,000-char limit) + 15–20 hashtags.
8. **Installed Skills:** Keep `watch`, `lemo-opuscar`, `style-66-animated-styles`, `earshot`, `real-sound`, `media-use`, and `youtube-niche-script` synced in `.agents/skills/`.
