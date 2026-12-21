# Style References & Custom Creative Direction

Edit this file on GitHub anytime to add new video references, hook formulas, or custom topic directions.
The AI generator reads this file on every run and adapts the script + visual pacing accordingly.

## Active Visual & Pacing Style
- **Reference Style:** `ig-reel-1` / `ig-reel-2` — high-pacing cream editorial card (`#FAF8F3`) + emerald accents (`#059669`) + progressive word-by-word captions.
- **Hook Rule (First 2 Seconds):** Open with a pattern-interrupt stat, hard truth, or relatable student mistake (e.g., *"90% of droppers repeat this exact October mistake..."*).
- **Pillar Styles:**
  - **Motivation:** Raw, empathetic mentor talk + reality check + actionable 3-step system.
  - **Story:** Mini case-study of a real/archetype JEE or NEET aspirant turning a low mock score into a top rank.
  - **Viral:** Contrarian myth-buster, rank-vs-marks truth bomb, or "things toppers never do" list.
  - **Concept:** **Tricky Concept Question / Confusing MCQ Challenge** (high-engagement format):
    1. Open with a tricky, counter-intuitive JEE/NEET question or **4-option MCQ (A/B/C/D)** where 80–90% of aspirants fall for a classic trap.
    2. Use an `mcq_quiz` card with `reveal_answer: false` first so viewers pause & think ("Comment your answer before I reveal it!").
    3. Break down **why the common trap options are WRONG** (the exact misconception) and **why the right option is CORRECT** using an `mcq_quiz` card with `reveal_answer: true`, plus `split_compare` / `checklist` beats.
  - **Queue:** Curated high-intent topics from the Neon PostgreSQL `topics_queue` table.

## Optional Reference Links / Notes
- Add any YouTube/Instagram reference URLs or specific style notes below:
  - https://mentskool.com (1:1 IIT/AIIMS Mentorship CTA)
