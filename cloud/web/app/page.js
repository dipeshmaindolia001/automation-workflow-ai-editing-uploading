"use client";

import { useEffect, useState } from "react";

const STAGES = [
  { key: "runner", label: "1. GitHub Runner" },
  { key: "generating_script", label: "2. Research & Script" },
  { key: "downloading_images", label: "3. Story Images" },
  { key: "rendering_video", label: "4. TTS & Render 9:16" },
  { key: "uploading_youtube", label: "5. YouTube Shorts" },
  { key: "uploading_instagram", label: "6. Instagram Reels" },
];

const STAGE_ORDER = {
  queued: 0,
  researching: 1,
  generating_script: 1,
  downloading_images: 2,
  rendering_video: 3,
  uploading_youtube: 4,
  uploading_instagram: 5,
  completed: 6,
};

function computeStepStates(latestRun, ghRun) {
  const ghActive = ghRun && (ghRun.status === "queued" || ghRun.status === "in_progress");
  if (!latestRun && !ghActive) return null;

  if (ghActive && (!latestRun || latestRun.status !== "running")) {
    return STAGES.map((s, idx) => ({
      ...s,
      state: idx === 0 ? "active" : "pending",
      note: idx === 0 ? `Runner ${ghRun.status}...` : "Waiting",
    }));
  }

  const st = latestRun?.stage || "queued";
  const isFailed = latestRun?.status === "failed" || st.startsWith("failed");
  const failTarget = st.replace("failed_", "");
  const curIdx = isFailed ? (STAGE_ORDER[failTarget] ?? 1) : (STAGE_ORDER[st] ?? 0);

  return STAGES.map((s, idx) => {
    if (st === "completed" && !isFailed) {
      return { ...s, state: "done", note: "Done" };
    }
    if (isFailed) {
      if (idx < curIdx) return { ...s, state: "done", note: "Done" };
      if (idx === curIdx) return { ...s, state: "failed", note: "Failed here" };
      return { ...s, state: "pending", note: "Skipped" };
    }
    if (idx < curIdx) return { ...s, state: "done", note: "Done" };
    if (idx === curIdx) return { ...s, state: "active", note: latestRun?.stage_detail || "Running..." };
    return { ...s, state: "pending", note: "Pending" };
  });
}

export default function DashboardPage() {
  const [data, setData] = useState(null);
  const [pillar, setPillar] = useState("Motivation");
  const [exam, setExam] = useState("Both");
  const [segment, setSegment] = useState("12th+Boards");
  const [customTopic, setCustomTopic] = useState("");
  const [dryRun, setDryRun] = useState(false);
  const [queueTopic, setQueueTopic] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [pinModal, setPinModal] = useState({ open: false, action: null });
  const [pinInput, setPinInput] = useState("");

  async function loadStatus() {
    try {
      const res = await fetch("/api/status", { cache: "no-store" });
      const json = await res.json();
      if (!res.ok) {
        setFeedback("Status API error: " + (json.error || res.status));
        return;
      }
      setData(json);
    } catch (e) {
      setFeedback("Failed to load Neon status: " + e.message);
    }
  }

  useEffect(() => {
    loadStatus();
  }, []);

  const latestRun = data?.recentRuns?.[0] || null;
  const ghRun = data?.latestGithubRun || null;
  const isLive =
    latestRun?.status === "running" ||
    ghRun?.status === "queued" ||
    ghRun?.status === "in_progress";

  useEffect(() => {
    if (!isLive) return;
    const timer = setInterval(loadStatus, 4000);
    return () => clearInterval(timer);
  }, [isLive]);

  async function executeWithPin(action, pinValue) {
    setBusy(true);
    setFeedback("");
    try {
      if (action === "trigger") {
        const res = await fetch("/api/trigger", {
          method: "POST",
          headers: { "Content-Type": "application/json", "x-admin-pin": pinValue },
          body: JSON.stringify({ pillar, exam, segment, topic: customTopic, dryRun, force: true }),
        });
        const json = await res.json();
        if (res.status === 401) {
          sessionStorage.removeItem("mentskool_pin");
          setPinModal({ open: true, action });
          throw new Error("Invalid Admin PIN. Please re-enter.");
        }
        if (!res.ok) throw new Error(json.error || "Trigger failed");
        sessionStorage.setItem("mentskool_pin", pinValue);
        setFeedback("Workflow dispatched! Live progress below updates automatically every 4s.");
        setCustomTopic("");
        setTimeout(loadStatus, 2000);
      } else if (action === "addTopic") {
        const res = await fetch("/api/topics", {
          method: "POST",
          headers: { "Content-Type": "application/json", "x-admin-pin": pinValue },
          body: JSON.stringify({ topic: queueTopic, exam, segment, pillar: "Queue" }),
        });
        const json = await res.json();
        if (res.status === 401) {
          sessionStorage.removeItem("mentskool_pin");
          setPinModal({ open: true, action });
          throw new Error("Invalid Admin PIN. Please re-enter.");
        }
        if (!res.ok) throw new Error(json.error || "Failed to add topic");
        sessionStorage.setItem("mentskool_pin", pinValue);
        setQueueTopic("");
        setFeedback("Added topic #" + (json.id || "") + " to Neon queue!");
        await loadStatus();
      }
    } catch (err) {
      setFeedback("Error: " + err.message);
    } finally {
      setBusy(false);
    }
  }

  function requestAction(action, e) {
    e.preventDefault();
    if (action === "addTopic" && !queueTopic.trim()) return;
    const saved = typeof window !== "undefined" ? sessionStorage.getItem("mentskool_pin") : "";
    if (saved) {
      executeWithPin(action, saved);
    } else {
      setPinInput("");
      setPinModal({ open: true, action });
    }
  }

  function submitPinModal(e) {
    e.preventDefault();
    const act = pinModal.action;
    setPinModal({ open: false, action: null });
    executeWithPin(act, pinInput);
  }

  const todayCount = data?.todayCount ?? 0;
  const dailyTarget = data?.dailyTarget ?? 5;
  const pct = Math.min(100, Math.round((todayCount / Math.max(dailyTarget, 1)) * 100));
  const flowSteps = computeStepStates(latestRun, ghRun);

  return (
    <main className="wrap">
      <div className="header">
        <div className="brand">Ment<span>skool</span> Cloud Studio</div>
        <div className="row">
          {ghRun?.htmlUrl && (
            <a href={ghRun.htmlUrl} target="_blank" rel="noreferrer" className="btn" style={{ background: "#fff", color: "#0f172a", border: "1.5px solid #e2e8f0" }}>
              GitHub Actions ↗
            </a>
          )}
          <button className="btn btn-sec" onClick={loadStatus}>Refresh</button>
        </div>
      </div>

      <div className="grid">
        <div className="card">
          <div className="kpi-label">Today&apos;s Uploaded Videos</div>
          <div className="kpi-val">{todayCount} / {dailyTarget}</div>
          <div className="bar-track"><div className="bar-fill" style={{ width: `${pct}%` }} /></div>
        </div>
        <div className="card">
          <div className="kpi-label">Pending Queue (Neon)</div>
          <div className="kpi-val">{data?.queueCounts?.pending ?? 0}</div>
        </div>
        <div className="card">
          <div className="kpi-label">Completed Videos</div>
          <div className="kpi-val">{data?.queueCounts?.done ?? 0}</div>
        </div>
      </div>

      {flowSteps && (
        <div className="card flow-box">
          <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <div>
              <div className="kpi-label">Latest Pipeline Execution Flow {isLive ? "• LIVE" : ""}</div>
              <div style={{ fontWeight: 800, fontSize: 15, marginTop: 4 }}>
                {latestRun ? `#${latestRun.id} (${latestRun.pillar} • ${latestRun.exam}): ${latestRun.topic}` : "Waiting for GitHub Runner..."}
              </div>
            </div>
            {latestRun && (
              <span className={`pill ${latestRun.status === "failed" ? "pill-err" : latestRun.status === "running" ? "pill-run" : latestRun.status === "partial_ok" ? "pill-warn" : ""}`}>
                {latestRun.status}
              </span>
            )}
          </div>
          <div className="flow-steps">
            {flowSteps.map((s) => (
              <div key={s.key} className={`flow-step ${s.state}`}>
                <div className="flow-title">
                  <span>{s.state === "done" ? "✓" : s.state === "active" ? "●" : s.state === "failed" ? "✕" : "○"}</span>
                  <span>{s.label}</span>
                </div>
                <div className="flow-sub">{s.note}</div>
              </div>
            ))}
          </div>
          {latestRun?.error && (
            <div style={{ marginTop: 12, fontSize: 12, color: "#b91c1c", fontWeight: 700 }}>
              Error: {latestRun.error}
            </div>
          )}
        </div>
      )}

      {feedback && <div className="card msg" style={{ marginBottom: 18 }}>{feedback}</div>}

      <div className="two-col">
        <form className="card" onSubmit={(e) => requestAction("trigger", e)}>
          <h3 style={{ marginTop: 0 }}>Trigger Video Now (GitHub Actions)</h3>
          <div className="row">
            <div className="field" style={{ flex: 1 }}>
              <label>Pillar</label>
              <select value={pillar} onChange={(e) => setPillar(e.target.value)}>
                <option value="Motivation">Motivation</option>
                <option value="Concept">Concept &amp; Tricks (Explainer + Shortcut)</option>
                <option value="Story">Story (Live Web + Images)</option>
                <option value="Viral">Viral (Reddit + News)</option>
                <option value="Queue">Queue (Next Pending)</option>
              </select>
            </div>
            <div className="field" style={{ flex: 1 }}>
              <label>Exam</label>
              <select value={exam} onChange={(e) => setExam(e.target.value)}>
                <option value="Both">Both</option>
                <option value="JEE">JEE</option>
                <option value="NEET">NEET</option>
              </select>
            </div>
            <div className="field" style={{ flex: 1 }}>
              <label>Segment</label>
              <select value={segment} onChange={(e) => setSegment(e.target.value)}>
                <option value="11th">11th</option>
                <option value="12th+Boards">12th+Boards</option>
                <option value="Dropper">Dropper</option>
              </select>
            </div>
          </div>
          <div className="field">
            <label>Custom Topic (optional — leave blank for AI/Queue)</label>
            <input
              type="text"
              placeholder="e.g. Why NCERT line-by-line beats 5 reference books"
              value={customTopic}
              onChange={(e) => setCustomTopic(e.target.value)}
            />
          </div>
          <div className="row" style={{ alignItems: "center", justifyContent: "space-between" }}>
            <label style={{ fontSize: 13, fontWeight: 700 }}>
              <input type="checkbox" checked={dryRun} onChange={(e) => setDryRun(e.target.checked)} /> Dry-run only (don&apos;t upload)
            </label>
            <button className="btn" type="submit" disabled={busy}>Run Cloud Pipeline</button>
          </div>
        </form>

        <form className="card" onSubmit={(e) => requestAction("addTopic", e)}>
          <h3 style={{ marginTop: 0 }}>Add Topic to Neon Queue</h3>
          <div className="field">
            <label>New Video Topic</label>
            <input
              type="text"
              placeholder="Enter topic for JEE/NEET aspirants..."
              value={queueTopic}
              onChange={(e) => setQueueTopic(e.target.value)}
            />
          </div>
          <button className="btn" type="submit" disabled={busy}>Add to Queue</button>
          <div style={{ marginTop: 14, fontSize: 12, color: "#475569" }}>
            Next pending in queue:
            <ul style={{ paddingLeft: 18, marginTop: 6 }}>
              {(data?.pendingTopics || []).slice(0, 4).map((t) => (
                <li key={t.id}><strong>[{t.exam}]</strong> {t.topic}</li>
              ))}
            </ul>
          </div>
        </form>
      </div>

      <div className="card">
        <h3 style={{ marginTop: 0 }}>Recent Cloud Video Runs</h3>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>Pillar</th>
                <th>Exam</th>
                <th>Topic</th>
                <th>Stage</th>
                <th>Duration</th>
                <th>YouTube</th>
                <th>IG</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {(data?.recentRuns || []).map((r) => (
                <tr key={r.id}>
                  <td>{r.id}</td>
                  <td>{r.pillar}</td>
                  <td>{r.exam}</td>
                  <td style={{ maxWidth: 300 }}>{r.topic}</td>
                  <td style={{ fontSize: 12, color: "#475569" }}>{r.stage || "—"}</td>
                  <td>{r.duration_sec ? `${r.duration_sec.toFixed(1)}s` : "—"}</td>
                  <td>
                    {r.youtube_id ? (
                      <a href={`https://youtube.com/shorts/${r.youtube_id}`} target="_blank" rel="noreferrer">Short ↗</a>
                    ) : "—"}
                  </td>
                  <td>{r.instagram_id || "—"}</td>
                  <td>
                    <span className={`pill ${r.status === "failed" ? "pill-err" : r.status === "running" ? "pill-run" : r.status === "partial_ok" ? "pill-warn" : ""}`}>
                      {r.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {pinModal.open && (
        <div className="modal-backdrop">
          <form className="modal" onSubmit={submitPinModal}>
            <h3 style={{ marginTop: 0, marginBottom: 8 }}>Enter Admin PIN</h3>
            <p style={{ fontSize: 13, color: "#475569", marginTop: 0 }}>
              Required to trigger cloud renders or modify the topic queue.
            </p>
            <div className="field">
              <input
                type="password"
                autoFocus
                placeholder="Admin PIN"
                value={pinInput}
                onChange={(e) => setPinInput(e.target.value)}
              />
            </div>
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" className="btn btn-sec" onClick={() => setPinModal({ open: false, action: null })}>Cancel</button>
              <button type="submit" className="btn">Confirm</button>
            </div>
          </form>
        </div>
      )}
    </main>
  );
}
