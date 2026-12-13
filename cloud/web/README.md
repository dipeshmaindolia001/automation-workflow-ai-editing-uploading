# Mentskool Cloud Studio (Vercel Free UI)

Deploy this folder (`cloud/web`) to **Vercel** for free:
1. Import repo `dipeshmaindolia001/automation-workflow-ai-editing-uploading` in Vercel.
2. Set **Root Directory** to `cloud/web`.
3. Add Environment Variables:
   - `DATABASE_URL`: your Neon PostgreSQL connection string
   - `GITHUB_TOKEN`: a GitHub Personal Access Token (with `repo` / `workflow` scope) for the "Run Cloud Pipeline" button
   - `ADMIN_PIN`: any secret PIN you want for triggering/adding topics
   - `DAILY_TARGET`: `5`
