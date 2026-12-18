import { useCallback, useEffect, useRef, useState } from "react";
import { api, openAlertsSocket, session } from "./api.js";
import Gate from "./components/Gate.jsx";
import Envelope from "./components/Envelope.jsx";
import Sources from "./components/Sources.jsx";
import DeletionDialog from "./components/DeletionDialog.jsx";
import AlertsDrawer from "./components/AlertsDrawer.jsx";
import ModelDialog from "./components/ModelDialog.jsx";
import Admin from "./components/Admin.jsx";
import ReportDialog from "./components/ReportDialog.jsx";
import { useSmoothScroll } from "./motion.js";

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
  const [me, setMe] = useState(null);
  const [reportOpen, setReportOpen] = useState(false);
  const [menu, setMenu] = useState(false);
  const menuRef = useRef(null);
  useSmoothScroll();
  useEffect(() => {           // close the menu on an outside click or Escape
    if (!menu) return;
    const off = (e) => { if (e.type === "keydown" ? e.key === "Escape" : !menuRef.current?.contains(e.target)) setMenu(false); };
    document.addEventListener("pointerdown", off);
    document.addEventListener("keydown", off);
    return () => { document.removeEventListener("pointerdown", off); document.removeEventListener("keydown", off); };
  }, [menu]);
  const [live, setLive] = useState(false);
  // The admin page has no button: open it with /#admin (and the secret admin key).
  const [view, setView] = useState(() => (window.location.hash === "#admin" ? "admin" : "app"));
  useEffect(() => {
    const on = () => setView(window.location.hash === "#admin" ? "admin" : "app");
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const leaveAdmin = () => { history.replaceState(null, "", window.location.pathname); setView("app"); };
  const [lang, setLangState] = useState(() => { try { return localStorage.getItem("el-lang") || "en"; } catch { return "en"; } });
  const setLang = (l) => { setLangState(l); try { localStorage.setItem("el-lang", l); } catch { /* storage off */ } };
  const loadMe = useCallback(() => { if (session.get()) api("/me").then(setMe).catch(() => {}); }, []);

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
    const t = setInterval(loadAlerts, live ? 60000 : 20000);    // polling is the fallback when the socket is down
    return () => clearInterval(t);
  }, [sess, loadAlerts, live]);

  // Live alerts: the server pushes new alerts over a WebSocket the moment they are created.
  useEffect(() => {
    if (!sess) return;
    loadMe();
    return openAlertsSocket({ onAlert: () => loadAlerts(), onState: setLive });
  }, [sess, loadAlerts, loadMe]);

  const download = () => { setMenu(false); setReportOpen(true); };   // preview first, download from there

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(""), 6000);
    return () => clearTimeout(t);
  }, [toast]);

  const onVerified = (s) => { session.set(s); setSess(s); };
  const signOut = () => {
    session.clear(); setSess(null); setScan(null); setAlerts(null); setMe(null); lastAlertId.current = null;
    try { sessionStorage.removeItem("el-admin-key"); } catch { /* storage off */ }
    if (view === "admin") leaveAdmin();
  };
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
            <svg className="ico-sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4.5" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></svg>
            <svg className="ico-moon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" /></svg>
          </button>
          {sess && (
            <>
              <span className={`live-dot wide-only ${live ? "on" : ""}`} title={live ? "New alerts arrive instantly" : "Checking for alerts every 20 seconds"}>
                {live ? "Live alerts" : "Alerts: polling"}
              </span>
              <button className="btn ghost wide-only" onClick={download} disabled={!scan}>Report (PDF)</button>
              <button className="btn ghost alerts-btn" onClick={() => { setDrawer(true); }}>
                Alerts{alerts?.unread ? <span className="badge">{alerts.unread}</span> : null}
              </button>
              <button className="btn ghost wide-only" onClick={signOut}>Sign out</button>
              <div className="menu-wrap narrow-only" ref={menuRef}>
                <button className={`btn ghost menu-btn ${menu ? "open" : ""}`} aria-expanded={menu} aria-controls="main-menu"
                  aria-label={menu ? "Close menu" : "Open menu"} onClick={() => setMenu(!menu)}>
                  <span aria-hidden="true" /><span aria-hidden="true" /><span aria-hidden="true" />
                </button>
                <nav id="main-menu" className={`menu-panel ${menu ? "open" : ""}`} aria-label="Menu" inert={!menu}>
                  <span className={`live-dot ${live ? "on" : ""}`}>{live ? "Live alerts" : "Alerts: polling"}</span>
                  <button className="menu-item" onClick={download} disabled={!scan}>Report (PDF)</button>
                  <button className="menu-item" onClick={() => { setMenu(false); signOut(); }}>Sign out</button>
                </nav>
              </div>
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
      ) : view === "admin" ? (
        <Admin onBack={leaveAdmin} />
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
            me={me}
            onMeChange={loadMe}
          />
          <div className="findings">
            {scan ? (
              <>
                <Sources scan={scan} onDelete={setDeletionFor} onMark={mark} lang={lang} setLang={setLang} />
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
      {reportOpen && <ReportDialog onClose={() => setReportOpen(false)} />}
      {toast && (
        <div className="toast" role="status">
          <strong>New alert.</strong> {toast}
          <button className="linkish" onClick={() => { setDrawer(true); setToast(""); }}>View</button>
        </div>
      )}
    </div>
  );
}
