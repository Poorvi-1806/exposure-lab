import { useCallback, useEffect, useRef, useState } from "react";
import { api, session } from "./api.js";
import Gate from "./components/Gate.jsx";
import Envelope from "./components/Envelope.jsx";
import Sources from "./components/Sources.jsx";
import Timeline from "./components/Timeline.jsx";
import NextSteps from "./components/NextSteps.jsx";
import DeletionDialog from "./components/DeletionDialog.jsx";
import AlertsDrawer from "./components/AlertsDrawer.jsx";
import ModelDialog from "./components/ModelDialog.jsx";
import Checkers from "./components/Checkers.jsx";

export default function App() {
  const [cfg, setCfg] = useState(null);
  const [sess, setSess] = useState(session.get());
  const [demo, setDemo] = useState(true);
  const [scan, setScan] = useState(null);
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState("");
  const [deletionFor, setDeletionFor] = useState(null);
  const [alerts, setAlerts] = useState(null);
  const [drawer, setDrawer] = useState(false);
  const [modelOpen, setModelOpen] = useState(false);
  const [toast, setToast] = useState("");
  const lastAlertId = useRef(null);

  useEffect(() => {
    api("/config").then((c) => {
      setCfg(c);
      setDemo(!c.live_breach_lookup);
    }).catch(() => setError("Can't reach the server. Is the API running?"));
  }, []);

  const runScan = useCallback(async (useDemo = demo) => {
    setScanning(true);
    setError("");
    try {
      setScan(await api("/scan", { method: "POST", body: { demo: useDemo } }));
    } catch (e) {
      if (e.status === 401) { session.clear(); setSess(null); }
      setError(e.message);
    } finally {
      setScanning(false);
    }
  }, [demo]);

  // First scan right after verification.
  useEffect(() => { if (sess && cfg && !scan) runScan(demo); }, [sess, cfg]); // eslint-disable-line

  // Poll alerts every 20 s while verified ("live" alerts without websockets).
  const loadAlerts = useCallback(async () => {
    if (!session.get()) return;
    try {
      const a = await api("/alerts");
      const newest = a.alerts[0]?.id ?? null;
      if (lastAlertId.current !== null && newest !== null && newest > lastAlertId.current) {
        setToast(a.alerts[0].title);
      }
      lastAlertId.current = newest ?? lastAlertId.current ?? 0;
      setAlerts(a);
    } catch { /* keep last state */ }
  }, []);
  useEffect(() => {
    if (!sess) return;
    loadAlerts();
    const t = setInterval(loadAlerts, 20000);
    return () => clearInterval(t);
  }, [sess, loadAlerts]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(""), 6000);
    return () => clearTimeout(t);
  }, [toast]);

  const onVerified = (s) => { session.set(s); setSess(s); };
  const signOut = () => { session.clear(); setSess(null); setScan(null); setAlerts(null); lastAlertId.current = null; };
  const toggleDemo = () => { const d = !demo; setDemo(d); if (sess) runScan(d); };
  const mark = async (action, done = true) => {
    await api("/actions", { method: "POST", body: { action, done } });
    runScan();
  };

  return (
    <div className={`shell${sess ? "" : " is-gate"}`}>
      <header className="topbar">
        <span />
        <div className="topbar-tools clay-pill">
          <label className={`switch ${demo ? "on" : ""}`} title="Demo data uses sample records, never your real results">
            <input type="checkbox" checked={demo} onChange={toggleDemo} />
            <span className="switch-track" aria-hidden="true"><span className="switch-thumb" /></span>
            Demo data
          </label>
          {sess && (
            <>
              <button className="btn ghost alerts-btn" onClick={() => { setDrawer(true); }}>
                Alerts{alerts?.unread ? <span className="badge">{alerts.unread}</span> : null}
              </button>
              <button className="btn ghost" onClick={signOut}>Sign out</button>
            </>
          )}
        </div>
      </header>

      {demo && sess && (
        <div className="demo-banner" role="status">
          <span className="demo-badge">Demo data</span>
          <span>Sample breaches of Indian companies, not real results for {sess.identity.value}.</span>
        </div>
      )}

      {error && <div className="error-bar" role="alert">{error}</div>}

      <div className="grain" aria-hidden="true" />

      {!sess ? (
        <Gate cfg={cfg} onVerified={onVerified} />
      ) : (
        <main className="workspace">
          <Envelope
            identity={sess.identity}
            scan={scan}
            scanning={scanning}
            alerts={alerts}
            demo={demo}
            onRescan={() => runScan()}
            onAlertsChange={loadAlerts}
            onToast={setToast}
            onModel={() => setModelOpen(true)}
          />
          <div className="findings">
            {scan ? (
              <>
                <Sources scan={scan} demo={demo} onChange={() => runScan()} onDelete={setDeletionFor} onMark={mark} />
                <NextSteps scan={scan} onMark={mark} onDelete={setDeletionFor} />
                <Checkers />
                <Timeline events={scan.timeline} />
              </>
            ) : (
              <p className="loading-line">{scanning ? "Checking data breaches..." : ""}</p>
            )}
          </div>
        </main>
      )}

      {sess && (
        <footer className="footer">
          <p>
            Breach data from <a href="https://haveibeenpwned.com" target="_blank" rel="noreferrer">Have I Been Pwned</a> (CC BY 4.0).
          </p>
        </footer>
      )}

      {deletionFor && <DeletionDialog company={deletionFor} onClose={() => setDeletionFor(null)} />}
      {drawer && <AlertsDrawer alerts={alerts} onClose={() => setDrawer(false)} onRead={loadAlerts} />}
      {modelOpen && <ModelDialog onClose={() => setModelOpen(false)} />}
      {toast && (
        <div className="toast" role="status">
          <strong>New alert.</strong> {toast}
          <button className="linkish" onClick={() => { setDrawer(true); setToast(""); }}>View</button>
        </div>
      )}
    </div>
  );
}
