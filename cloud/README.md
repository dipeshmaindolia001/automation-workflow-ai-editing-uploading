# Mentskool Cloud Video Automation (`cloud/`)

100% automated, \$0/month cloud pipeline running on **GitHub Actions + Neon PostgreSQL**.

## Dynamic Controls (Edit Directly on GitHub)
- [config/schedule.json](config/schedule.json):
  - `enabled`: `true` / `false` master switch
  - `daily_target`: `5` (safe under YouTube's 6/day free quota cap)
  - `content_mix`: rotation of `Queue`, `Motivation`, `Viral`, `Story`
  - `upload_youtube` / `upload_instagram`: toggle platforms
  - `tts_mode`: `gemini_with_edge_fallback` (or `edge` for 100% free unlimited TTS)
- [config/rules.md](config/rules.md): brand voice, language, captions, and visual rules.
- [config/references.md](config/references.md): paste new reference links, hooks, or style notes anytime.

## GitHub Secrets Required
- `DATABASE_URL` (Neon PostgreSQL)
- `GEMINI_API_KEY`
- `YOUTUBE_TOKEN_JSON` (contents of `token.json`)
- `YOUTUBE_CLIENT_SECRETS_JSON` (contents of `client_secrets.json`)
- `IG_USER_ID`
- `IG_ACCESS_TOKEN`
