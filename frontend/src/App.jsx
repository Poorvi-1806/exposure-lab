import { useCallback, useEffect, useRef, useState } from "react";
import { api, session } from "./api.js";
import Gate from "./components/Gate.jsx";
import Envelope from "./components/Envelope.jsx";
import Sources from "./components/Sources.jsx";
import DeletionDialog from "./components/DeletionDialog.jsx";
import AlertsDrawer from "./components/AlertsDrawer.jsx";
import ModelDialog from "./components/ModelDialog.jsx";

export default function App() {
  const [cfg, setCfg] = useState(null);
  const [sess, setSess] = useState(session.get());
  const [demo, setDemo] = useState(true);
  const [theme, setTheme] = useState(() => {
    try { const t = localStorage.getItem("el-theme"); if (t) return t; } catch { /* storage off */ }
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem("el-theme", theme); } catch { /* storage off */ }
  }, [theme]);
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
          <button className="btn ghost theme-toggle" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"} title={theme === "dark" ? "Light mode" : "Dark mode"}>
            {theme === "dark"
              ? <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4.5" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>
              : <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" /></svg>}
          </button>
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
          <span>Sample results, not your real data.</span>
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
                <Sources scan={scan} onDelete={setDeletionFor} onMark={mark} />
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
