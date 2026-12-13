# Mentskool Cloud Video Automation — Standing Rules

Edit this file directly on GitHub to change your video style, language, tone, captions, or visual rules. The cloud pipeline reads this file on every run.

1. **Brand & Positioning:** Always use **Mentskool** (`mentskool.com`). Mentskool is a 1:1 mentorship platform for JEE Main, JEE Advanced, and NEET-UG aspirants (Class 11, Class 12+Boards, Droppers) with IIT & AIIMS mentors, monthly cohorts, and flexible month-to-month plans.
2. **Real Date Awareness:** Always respect `CURRENT DATE` injected at runtime. Never reference past months as upcoming.
3. **Script & Voiceover (English + Hinglish):**
   - Always use natural **English + Hinglish** (~60% simple conversational English, ~40% natural Hinglish in Roman script — NEVER Devanagari/Urdu). Sound like a real Indian IIT/AIIMS senior mentoring a student. No AI buzzwords or tough vocabulary.
   - Keep Shorts punchy: ~90–125 words (~35–45 seconds spoken).
   - Every word in `tts_script` must match `script` word-for-word, with phonetic spelling for crystal-clear pronunciation: `JEE` -> `J E E`, `NEET` -> `neet`, `AIIMS` -> `Aims`, `PYQ` -> `P Y Q`, `PYQs` -> `P Y Qs`, `IIT` -> `I I T`, `IITians` -> `I I Tians`, `NCERT` -> `N C E R T`, `NTA` -> `N T A`, `CBSE` -> `C B S E`, `Mentskool` -> `Mentschool`.
4. **Captions:**
   - Progressive word-by-word reveal synced to exact word timestamps, matching the spoken English + Hinglish words in clean Roman script.
   - Normalize homophones & acronyms in captions (`neat` -> `NEET`, `gee` -> `JEE`, `mentschool` -> `Mentskool`, `itns` -> `IITians`, `pyq` -> `PYQ`, `iit` -> `IIT`, `aiims` -> `AIIMS`, `ncert` -> `NCERT`, `nta` -> `NTA`, `cbse` -> `CBSE`).
5. **Bold Animated Main Heading:**
   - Show a short, bold, animated heading banner (e.g. `JEE 2027 • ...` or `NEET 2027 • ...`) during the opening seconds.
6. **High-Pacing Visuals (9:16 Vertical 1080x1920):**
   - Warm light-cream canvas (`#FAF8F3`), Mentskool Emerald (`#10b981` / `#059669`) & Teal (`#14b8a6`).
   - Fast scene changes (~3–4s per beat) with animated SVG ring gauges, bar charts, checklists, timelines, and vs-comparisons.
   - Rotating watermark-level background image (`opacity: 0.14`) matched to `exam` (`JEE` -> IIT, `NEET` -> AIIMS, `Both` -> aspirant/study).
7. **YouTube & Instagram SEO:**
   - YouTube Title `<= 100` chars with `#Shorts`.
   - Rich keyword-focused YouTube description (`~3,000–4,200` chars) + 15–20 hashtags.
   - Engaging Instagram Reels caption with CTA and hashtags.
