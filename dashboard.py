"""Lightweight CI/CD Pipeline Dashboard UI for MenTool Automation Workflow.

Run:
    .venv\\Scripts\\python.exe dashboard.py
Then open http://127.0.0.1:8765 in your browser.
"""

from __future__ import annotations

import http.server
import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

PORT = 8765
STATUS_FILE = Path("pipeline_status.json")
QUEUE_FILE = Path("topics_queue.json")
LOG_FILE = Path("output_metadata/last_run.log")

HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>MenTool CI/CD Video Pipeline</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; background: #f6f7fb; color: #161e2e; margin: 0; padding: 28px; }
    .wrap { max-width: 960px; margin: 0 auto; }
    .card { background: #fff; border: 1px solid #e2e6ef; border-radius: 14px; padding: 20px 24px; margin-bottom: 18px; }
    h1 { margin: 0 0 6px; font-size: 22px; }
    .muted { color: #64748b; font-size: 14px; }
    .stages { display: grid; grid-template-columns: repeat(5, 1fr); gap: 10px; margin-top: 16px; }
    .stage { padding: 12px; border-radius: 10px; border: 1px solid #e2e6ef; text-align: center; font-size: 13px; font-weight: 600; }
    .pending { background: #f8fafc; color: #64748b; }
    .running { background: #eff6ff; color: #1d4ed8; border-color: #93c5fd; }
    .done { background: #ecfdf5; color: #047857; border-color: #6ee7b7; }
    .failed { background: #fef2f2; color: #b91c1c; border-color: #fca5a5; }
    .skipped { background: #f1f5f9; color: #94a3b8; }
    .actions { display: flex; gap: 10px; margin-top: 14px; flex-wrap: wrap; }
    button { background: #2563eb; color: #fff; border: 0; padding: 10px 16px; border-radius: 8px; font-weight: 600; cursor: pointer; }
    button.secondary { background: #0f172a; }
    pre { background: #0f172a; color: #e2e8f0; padding: 14px; border-radius: 10px; font-size: 12px; max-height: 220px; overflow: auto; }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1>Mentskool Automation Pipeline</h1>
      <div class="muted">Workspace: D:\\Ai-editing &nbsp;|&nbsp; Export: D:\\export\\mentool</div>
      <div class="actions">
        <button onclick="triggerRun('generate')">1. Generate Script Only</button>
        <button onclick="triggerRun('render')">2. Generate + Render Video</button>
        <button class="secondary" onclick="triggerRun('full')">3. Full Run (Render + YT + IG)</button>
      </div>
    </div>

    <div class="card">
      <div><strong>Current Topic:</strong> <span id="topic">—</span></div>
      <div class="muted" id="detail">Waiting for run...</div>
      <div class="stages" id="stages"></div>
    </div>

    <div class="card">
      <strong>Topic Queue (100 JEE/NEET Topics):</strong> <span id="queueStats" class="muted"></span>
      <pre id="logs">No logs yet.</pre>
    </div>
  </div>
  <script>
    const LABELS = {
      topic_and_script: "1. Script",
      tts_voiceover: "2. Voiceover",
      video_render: "3. 9:16 Render",
      youtube_upload: "4. YouTube",
      instagram_upload: "5. Instagram"
    };
    async function triggerRun(mode) {
      await fetch('/api/run?mode=' + mode, { method: 'POST' });
      refresh();
    }
    async function refresh() {
      const res = await fetch('/api/status');
      const data = await res.json();
      document.getElementById('topic').textContent = data.status.topic || 'Idle';
      document.getElementById('detail').textContent = (data.status.detail || '') + (data.status.output_video ? ' | ' + data.status.output_video : '');
      const stagesEl = document.getElementById('stages');
      stagesEl.innerHTML = Object.entries(LABELS).map(([k, label]) => {
        const st = (data.status.stages && data.status.stages[k]) || 'pending';
        return `<div class="stage ${st}">${label}<br><small>${st}</small></div>`;
      }).join('');
      document.getElementById('queueStats').textContent = `${data.queue.pending} pending / ${data.queue.done} completed`;
      document.getElementById('logs').textContent = data.log || 'No logs yet.';
    }
    refresh();
    setInterval(refresh, 2000);
  </script>
</body>
</html>
"""


class DashboardHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def _send_json(self, payload: dict, code: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/status":
            status = json.loads(STATUS_FILE.read_text(encoding="utf-8")) if STATUS_FILE.exists() else {}
            queue = json.loads(QUEUE_FILE.read_text(encoding="utf-8")) if QUEUE_FILE.exists() else []
            pending = sum(1 for item in queue if item.get("status") == "pending")
            done = sum(1 for item in queue if item.get("status") == "done")
            log_text = LOG_FILE.read_text(encoding="utf-8")[-4000:] if LOG_FILE.exists() else ""
            self._send_json({"status": status, "queue": {"pending": pending, "done": done}, "log": log_text})
            return

        body = HTML_PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/run":
            self._send_json({"error": "Not found"}, code=404)
            return

        mode = "skip-upload"
        if "mode=generate" in parsed.query:
            mode = "generate"
        elif "mode=full" in parsed.query:
            mode = "full"

        cmd = [sys.executable, "master_pipeline.py"]
        if mode == "generate":
            cmd.append("--generate-only")
        elif mode == "render":
            cmd.append("--skip-upload")

        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        log_fh = LOG_FILE.open("w", encoding="utf-8")
        subprocess.Popen(cmd, stdout=log_fh, stderr=subprocess.STDOUT)
        self._send_json({"started": True, "cmd": cmd})


if __name__ == "__main__":
    print(f"MenTool CI/CD Dashboard running at http://127.0.0.1:{PORT}")
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), DashboardHandler).serve_forever()
