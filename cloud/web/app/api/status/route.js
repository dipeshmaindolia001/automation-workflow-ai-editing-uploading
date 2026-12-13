import { NextResponse } from "next/server";
import { getPool } from "../../../lib/db";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const pool = getPool();
    const [todayRes, queueRes, runsRes, pendingListRes] = await Promise.all([
      pool.query(
        "SELECT COUNT(*)::int AS cnt FROM video_runs WHERE run_date = CURRENT_DATE AND status IN ('published', 'partial_ok', 'dry_run_ok')"
      ),
      pool.query("SELECT status, COUNT(*)::int AS cnt FROM topics_queue GROUP BY status"),
      pool.query(
        `SELECT id, run_date, pillar, exam, segment, topic, tts_engine, duration_sec, youtube_id, instagram_id, status, error, created_at
         FROM video_runs ORDER BY id DESC LIMIT 20`
      ),
      pool.query(
        "SELECT id, exam, segment, pillar, topic FROM topics_queue WHERE status = 'pending' ORDER BY id ASC LIMIT 12"
      ),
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
    });
  } catch (err) {
    return NextResponse.json({ error: err.message }, { status: 500 });
  }
}
