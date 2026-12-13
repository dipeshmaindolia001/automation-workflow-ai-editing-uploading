import { NextResponse } from "next/server";
import { checkPin, getPool } from "../../../lib/db";

export async function POST(req) {
  if (!checkPin(req)) {
    return NextResponse.json({ error: "Invalid Admin PIN" }, { status: 401 });
  }
  try {
    const { topic, exam = "Both", segment = "12th+Boards", pillar = "Queue" } = await req.json();
    if (!topic || !topic.trim()) {
      return NextResponse.json({ error: "Topic is required" }, { status: 400 });
    }
    const pool = getPool();
    const res = await pool.query(
      `INSERT INTO topics_queue (exam, segment, pillar, topic, status, source)
       VALUES ($1, $2, $3, $4, 'pending', 'web_ui')
       ON CONFLICT (topic) DO NOTHING
       RETURNING id`,
      [exam, segment, pillar, topic.trim()]
    );
    return NextResponse.json({ ok: true, id: res.rows[0]?.id ?? null });
  } catch (err) {
    return NextResponse.json({ error: err.message }, { status: 500 });
  }
}
