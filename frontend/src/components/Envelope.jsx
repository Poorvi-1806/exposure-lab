import { useEffect, useState } from "react";
import { api } from "../api.js";

const LEVELS = ["Safe", "Low", "Moderate", "High Danger"];
const levelKey = (l) => (l || "").toLowerCase().replace(" ", "-");

function useCountUp(target) {
  const [n, setN] = useState(0);
  useEffect(() => {
    if (target == null) return;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce) { setN(target); return; }
    let raf, start;
    const from = 0, dur = 900;
    const step = (t) => {
      start ??= t;
      const p = Math.min((t - start) / dur, 1);
      setN(Math.round(from + (target - from) * (1 - Math.pow(1 - p, 3))));
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target]);
  return n;
}

function ago(ts) {
  if (!ts) return "not yet";
  const m = Math.round((Date.now() / 1000 - ts) / 60);
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : `${Math.round(m / 60)} h ago`;
}

export default function Envelope({ identity, scan, scanning, alerts, demo, onRescan, onAlertsChange, onToast, onModel }) {
  const a = scan?.assessment;
  const shown = useCountUp(a?.score);
  const [busy, setBusy] = useState(false);
  const monitoring = alerts?.monitoring;

  const toggleMonitor = async () => {
    await api("/monitoring", { method: "POST", body: { enabled: !monitoring } });
    onAlertsChange();
  };
  const runNow = async () => {
    setBusy(true);
    try {
      const r = await api("/monitoring/run-now", { method: "POST" });
      onToast(r.new_exposures ? `${r.new_exposures} new exposure found` : "Checked just now. Nothing new.");
      onAlertsChange();
    } finally { setBusy(false); }
  };
  const simulate = async () => {
    setBusy(true);
    try {
      await api("/monitoring/simulate", { method: "POST" });
      await onAlertsChange();
      onRescan();
    } finally { setBusy(false); }
  };

  const bd = Object.fromEntries((a?.breakdown || []).map((b) => [b.key, b]));
  const order = ["passwords", "phone_numbers", "home_address", "financial_ids", "account_secrets", "birth_date"];

  return (
    <aside className={`envelope panel level-${levelKey(a?.level)}`} aria-busy={scanning}>
      <div className="tint" aria-hidden="true" />
      <div className="window window-id">
        <span className="window-label">{identity.kind === "email" ? "Email checked" : "Phone checked"}</span>
        <span className="window-addr">{identity.value}</span>
      </div>

      <section className="score" aria-live="polite">
        {a ? (
          <>
            <div className="score-dial" style={{ "--p": shown }}>
              <div className="score-core">
                <span className="score-num">{shown}</span>
                <span className="score-of">out of 100</span>
              </div>
            </div>
            <p className="score-level">{a.level}{a.incomplete ? " (incomplete)" : ""}</p>
            <ol className="scale" aria-label="Risk scale">
              {LEVELS.map((l) => (
                <li key={l} className={l === a.level ? "current" : ""}>{l}</li>
              ))}
            </ol>
            <p className="score-summary">{a.summary}</p>
          </>
        ) : (
          <p className="score-summary">{scanning ? "Scanning..." : "No scan yet."}</p>
        )}
      </section>

      {a && (
        <section className="breakdown">
          <h2>What's exposed</h2>
          <ul className="bd-tiles">
            {order.map((k) => bd[k] && (
              <li key={k} className={bd[k].count ? "hit" : "zero"}>
                <span className="bd-num">{bd[k].count}</span>
                <span className="bd-label">{bd[k].label}</span>
              </li>
            ))}
          </ul>
          <p className="fine">
            Score parts: breaches {a.components.breaches}, paste sites {a.components.public_web} points.{" "}
            <button className="linkish" onClick={onModel}>How it's calculated</button>
          </p>
        </section>
      )}

      <section className="monitor">
        <div className="monitor-head">
          <h2>Keep watching</h2>
          <label className={`switch ${monitoring ? "on" : ""}`}>
            <input type="checkbox" checked={!!monitoring} onChange={toggleMonitor} />
            <span className="switch-track" aria-hidden="true"><span className="switch-thumb" /></span>
            {monitoring ? "On" : "Off"}
          </label>
        </div>
        <p className="fine">
          {monitoring
            ? `We re-check in the background while the server is awake and alert you about anything new. Last check: ${ago(alerts?.last_scan_at)}${alerts?.next_run ? `. Next: ${new Date(alerts.next_run).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : ""}.`
            : "Turn this on and we'll re-check in the background and alert you when you show up somewhere new."}
        </p>
        <div className="row-links">
          <button className="linkish" onClick={onRescan} disabled={scanning}>Scan again</button>
          {monitoring && <button className="linkish" onClick={runNow} disabled={busy}>Check for new exposures now</button>}
          {monitoring && demo && <button className="linkish" onClick={simulate} disabled={busy}>Simulate a new exposure (demo)</button>}
        </div>
      </section>
    </aside>
  );
}
