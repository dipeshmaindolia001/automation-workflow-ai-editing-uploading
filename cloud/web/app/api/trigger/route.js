import { NextResponse } from "next/server";
import { checkPin } from "../../../lib/db";

export async function POST(req) {
  if (!checkPin(req)) {
    return NextResponse.json({ error: "Invalid Admin PIN" }, { status: 401 });
  }
  const token = process.env.GITHUB_TOKEN;
  const repo = process.env.GITHUB_REPO || "dipeshmaindolia001/automation-workflow-ai-editing-uploading";
  if (!token) {
    return NextResponse.json({ error: "GITHUB_TOKEN env var is not set on Vercel" }, { status: 500 });
  }

  try {
    const body = await req.json();
    const resp = await fetch(
      `https://api.github.com/repos/${repo}/actions/workflows/cloud_auto_video.yml/dispatches`,
      {
        method: "POST",
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: "application/vnd.github+json",
          "X-GitHub-Api-Version": "2022-11-28",
        },
        body: JSON.stringify({
          ref: "main",
          inputs: {
            dry_run: body.dryRun ? "true" : "false",
            force: body.force !== false ? "true" : "false",
            pillar: body.pillar || "",
            topic: body.topic || "",
            exam: body.exam || "",
            segment: body.segment || "",
          },
        }),
      }
    );

    if (!resp.ok) {
      const txt = await resp.text();
      return NextResponse.json({ error: `GitHub API ${resp.status}: ${txt}` }, { status: 502 });
    }
    return NextResponse.json({ ok: true, actionsUrl: `https://github.com/${repo}/actions` });
  } catch (err) {
    return NextResponse.json({ error: err.message }, { status: 500 });
  }
}
