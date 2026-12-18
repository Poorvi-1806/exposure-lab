import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import FaceLock, { faceToken } from "./FaceLock.jsx";

const LEVELS = ["Safe", "Low", "Moderate", "High Danger"];
const levelKey = (l) => (l || "").toLowerCase().replace(" ", "-");

// Keeps the left panel moving with the page: scrolling the right side also scrolls the
// left panel, so both reach their bottom together (and their top together on the way up).
// Scrolling directly over the left panel still scrolls it on its own.
function useLinkedScroll(ref) {
  useEffect(() => {
    const wide = window.matchMedia("(min-width: 961px)");
    let lastY = window.scrollY;
    const onScroll = () => {
      const el = ref.current;
      const y = window.scrollY;
      const dy = y - lastY;
      lastY = y;
      if (!el || !wide.matches || dy === 0) return;
      const panelMax = el.scrollHeight - el.clientHeight;
      if (panelMax <= 0) return;
      const pageMax = document.documentElement.scrollHeight - window.innerHeight;
      if (dy > 0) {
        const pageLeft = pageMax - (y - dy);
        const panelLeft = panelMax - el.scrollTop;
        el.scrollTop += pageLeft > 0 ? (dy * panelLeft) / pageLeft : panelLeft;
      } else {
        const pageDone = y - dy;
        el.scrollTop += pageDone > 0 ? (dy * el.scrollTop) / pageDone : -el.scrollTop;
      }
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [ref]);
}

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

export default function Envelope({ identity, scan, scanning, alerts, demo, onRescan, onAlertsChange, onToast, onModel, me, onMeChange }) {
  const [faceOpen, setFaceOpen] = useState(false);
  const removeFace = async () => {
    if (!window.confirm("Delete your saved face code? You can set Face Lock up again any time.")) return;
    await api("/face", { method: "DELETE" });
    faceToken.clear(identity.value);
    onToast("Face data deleted.");
    onMeChange();
  };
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

  const panelRef = useRef(null);
  useLinkedScroll(panelRef);

  const bd = Object.fromEntries((a?.breakdown || []).map((b) => [b.key, b]));
  const order = ["passwords", "phone_numbers", "home_address", "financial_ids", "account_secrets", "birth_date"];

  return (
    <aside ref={panelRef} className={`envelope panel level-${levelKey(a?.level)}`} aria-busy={scanning} data-lenis-prevent>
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
            <p className="score-level"><span className="word-mask"><span className="word" key={`${a.level}-${scan.mode}`}>{a.level}{a.incomplete ? " (incomplete)" : ""}</span></span></p>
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
            ? `Last check: ${ago(alerts?.last_scan_at)}${alerts?.next_run ? `. Next: ${new Date(alerts.next_run).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : ""}.`
            : "Get an alert if you show up somewhere new."}
        </p>
        <div className="row-links">
          <button className="linkish" onClick={onRescan} disabled={scanning}>Scan again</button>
          {monitoring && <button className="linkish" onClick={runNow} disabled={busy}>Check now</button>}
          {monitoring && demo && <button className="linkish" onClick={simulate} disabled={busy}>Simulate a leak (demo)</button>}
        </div>
      </section>

      {me?.face?.available && identity.kind === "email" && (
        <section className="monitor facelock-panel">
          <div className="monitor-head">
            <h2>Face Lock</h2>
            <span className={`status-pill ${me.face.enrolled ? (me.face.locked ? "warn" : "on") : ""}`}>
              {me.face.enrolled ? (me.face.locked ? "Locked" : "On") : "Off"}
            </span>
          </div>
          <p className="fine">
            {!me.face.enrolled ? "Sign in with your face next time, instead of waiting for a code."
              : me.face.locked ? "Locked after 3 misses. Signing in with an email code unlocks it."
              : "Your face is saved as an encrypted code, never a photo."}
          </p>
          <div className="row-links">
            {!me.face.enrolled
              ? <button className="linkish" onClick={() => setFaceOpen(true)}>Set up Face Lock</button>
              : <><button className="linkish" onClick={() => setFaceOpen(true)}>Set up again</button>
                  <button className="linkish danger" onClick={removeFace}>Delete my face data</button></>}
          </div>
          {faceOpen && <FaceLock mode="enroll" identity={identity} onClose={() => setFaceOpen(false)}
            onDone={() => { onMeChange(); onToast("Face Lock is on."); }} />}
        </section>
      )}
    </aside>
  );
}
