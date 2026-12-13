import { NextResponse } from "next/server";
import { getPool } from "../../../lib/db";

export const dynamic = "force-dynamic";

async function fetchLatestGithubRun() {
  const token = process.env.GITHUB_TOKEN;
  const repo = process.env.GITHUB_REPO || "dipeshmaindolia001/automation-workflow-ai-editing-uploading";
  if (!token) return null;
  try {
    const resp = await fetch(
      `https://api.github.com/repos/${repo}/actions/workflows/cloud_auto_video.yml/runs?per_page=1`,
      {
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28",
        },
        cache: "no-store",
      }
    );
    if (!resp.ok) return null;
    const json = await resp.json();
    const run = json.workflow_runs?.[0];
    if (!run) return null;
    return {
      id: run.id,
      status: run.status,
      conclusion: run.conclusion,
      htmlUrl: run.html_url,
      createdAt: run.created_at,
    };
  } catch {
    return null;
  }
}

export async function GET() {
  try {
    const pool = getPool();
    const [todayRes, queueRes, runsRes, pendingListRes, ghRun] = await Promise.all([
      pool.query(
        "SELECT COUNT(*)::int AS cnt FROM video_runs WHERE run_date = CURRENT_DATE AND status IN ('published', 'partial_ok')"
      ),
      pool.query("SELECT status, COUNT(*)::int AS cnt FROM topics_queue GROUP BY status"),
      pool.query(
        `SELECT id, run_date, pillar, exam, segment, topic, tts_engine, duration_sec, youtube_id, instagram_id,
                COALESCE(stage, status) AS stage, stage_detail, status, error, created_at
         FROM video_runs ORDER BY id DESC LIMIT 20`
      ),
      pool.query(
        "SELECT id, exam, segment, pillar, topic FROM topics_queue WHERE status = 'pending' ORDER BY id ASC LIMIT 12"
      ),
      fetchLatestGithubRun(),
    ]);

    const queueCounts = {};
    for (const r of queueRes.rows) {
      queueCounts[r.status] = r.cnt;
    }

    return NextResponse.json({
      todayCount: todayRes.rows[0]?.cnt ?? 0,
      dailyTarget: Number(process.env.DAILY_TARGET || 5),
      queueCounts,
      recentRuns: runsRes.rows,
      pendingTopics: pendingListRes.rows,
      latestGithubRun: ghRun,
    });
  } catch (err) {
    return NextResponse.json({ error: err.message }, { status: 500 });
  }
}
