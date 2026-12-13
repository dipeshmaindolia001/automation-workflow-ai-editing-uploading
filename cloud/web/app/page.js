"use client";

import { useEffect, useState } from "react";

export default function DashboardPage() {
  const [data, setData] = useState(null);
  const [pin, setPin] = useState("");
  const [pillar, setPillar] = useState("Motivation");
  const [exam, setExam] = useState("Both");
  const [segment, setSegment] = useState("12th+Boards");
  const [customTopic, setCustomTopic] = useState("");
  const [dryRun, setDryRun] = useState(false);
  const [queueTopic, setQueueTopic] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");

  async function loadStatus() {
    try {
      const res = await fetch("/api/status", { cache: "no-store" });
      const json = await res.json();
      setData(json);
    } catch (e) {
      setFeedback("Failed to load Neon status: " + e.message);
    }
  }

  useEffect(() => {
    loadStatus();
  }, []);

  async function triggerRun(e) {
    e.preventDefault();
    setBusy(true);
    setFeedback("");
    try {
      const res = await fetch("/api/trigger", {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-admin-pin": pin },
        body: JSON.stringify({ pillar, exam, segment, topic: customTopic, dryRun, force: true }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.error || "Trigger failed");
      setFeedback("GitHub Actions workflow started! Check Actions or refresh in ~3 mins.");
      setCustomTopic("");
    } catch (err) {
      setFeedback("Error: " + err.message);
    } finally {
      setBusy(false);
    }
  }

  async function addTopic(e) {
    e.preventDefault();
    if (!queueTopic.trim()) return;
    setBusy(true);
    setFeedback("");
    try {
      const res = await fetch("/api/topics", {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-admin-pin": pin },
        body: JSON.stringify({ topic: queueTopic, exam, segment, pillar: "Queue" }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.error || "Failed to add topic");
      setQueueTopic("");
      setFeedback("Added topic #" + (json.id || "") + " to Neon queue!");
      await loadStatus();
    } catch (err) {
      setFeedback("Error: " + err.message);
    } finally {
      setBusy(false);
    }
  }

  const todayCount = data?.todayCount ?? 0;
  const dailyTarget = data?.dailyTarget ?? 5;
  const pct = Math.min(100, Math.round((todayCount / Math.max(dailyTarget, 1)) * 100));

  return (
    <main className="wrap">
      <div className="header">
        <div className="brand">Ment<span>skool</span> Cloud Studio</div>
        <div className="row">
          <input
            type="password"
            placeholder="Admin PIN (if set)"
            value={pin}
            onChange={(e) => setPin(e.target.value)}
            style={{ width: 160 }}
          />
          <button className="btn btn-sec" onClick={loadStatus}>Refresh</button>
        </div>
      </div>

      <div className="grid">
        <div className="card">
          <div className="kpi-label">Today&apos;s Progress</div>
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

      {feedback && <div className="card msg" style={{ marginBottom: 18 }}>{feedback}</div>}

      <div className="two-col">
        <form className="card" onSubmit={triggerRun}>
          <h3 style={{ marginTop: 0 }}>Trigger Video Now (GitHub Actions)</h3>
          <div className="row">
            <div className="field" style={{ flex: 1 }}>
              <label>Pillar</label>
              <select value={pillar} onChange={(e) => setPillar(e.target.value)}>
                <option value="Motivation">Motivation</option>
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

        <form className="card" onSubmit={addTopic}>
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
                  <td style={{ maxWidth: 340 }}>{r.topic}</td>
                  <td>{r.duration_sec ? `${r.duration_sec.toFixed(1)}s` : "—"}</td>
                  <td>
                    {r.youtube_id ? (
                      <a href={`https://youtube.com/shorts/${r.youtube_id}`} target="_blank" rel="noreferrer">Short ↗</a>
                    ) : "—"}
                  </td>
                  <td>{r.instagram_id || "—"}</td>
                  <td>
                    <span className={`pill ${r.status === "failed" ? "pill-err" : r.status === "partial_ok" ? "pill-warn" : ""}`}>
                      {r.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </main>
  );
}
