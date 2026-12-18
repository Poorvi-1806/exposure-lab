import { useEffect, useState } from "react";
import { api, apiDownload } from "../api.js";

const fmt = (t) => new Date(t * 1000).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const tone = (r) => (/matched|saved|answered by ai|deleted/i.test(r) ? "ok" : /no match|refused|locked/i.test(r) ? "bad" : /template|retry|timed out/i.test(r) ? "warn" : "");

const KEY = "el-admin-key";
const readKey = () => { try { return sessionStorage.getItem(KEY) || ""; } catch { return ""; } };

export default function Admin({ onBack }) {
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const [key, setKey] = useState(readKey);
  const [typed, setTyped] = useState("");
  const hdr = { "X-Admin-Key": key };
  useEffect(() => {
    if (!key) return;
    api("/admin/summary", { headers: { "X-Admin-Key": key } }).then(setD).catch((e) => {
      setErr(e.message);
      if (e.status === 403) { try { sessionStorage.removeItem(KEY); } catch { /* off */ } setKey(""); }
    });
  }, [key]);
  if (!key) return (
    <main className="admin">
      <form className="slab admin-key" onSubmit={(e) => { e.preventDefault(); setErr(""); try { sessionStorage.setItem(KEY, typed); } catch { /* off */ } setKey(typed); }}>
        <h1>Admin</h1>
        <p className="muted">Only for the site owner. Enter the admin key set on the server (ADMIN_KEY).</p>
        <label className="field"><span>Admin key</span>
          <input type="password" autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} required /></label>
        {err && <p className="form-error" role="alert">{err}</p>}
        <div className="row-actions"><button className="btn primary" disabled={!typed}>Open admin page</button>
          <button type="button" className="btn" onClick={onBack}>Back to app</button></div>
      </form>
    </main>
  );

  const tiles = d ? [
    ["Scans in the last 24 h", d.stats.scans_24h],
    ["Verified users", d.stats.verified_users],
    ["Face Lock users", d.stats.face_users],
    ["Scam, link, screenshot and photo checks", d.stats.checks],
    ["AI answers from backup templates", d.stats.ai_template_share == null ? "–" : `${Math.round(d.stats.ai_template_share * 100)}%`],
  ] : [];

  return (
    <main className="admin">
      <div className="admin-head">
        <div>
          <h1>Admin <span className="role-pill">Admin role</span></h1>
          <p className="muted">Totals and an audit trail. No emails, phone numbers or photos are shown here, only pseudonymous IDs.</p>
        </div>
        <div className="row-actions">
          <button className="btn" onClick={() => apiDownload("/admin/audit.csv", "exposure_lab_audit.csv", hdr).catch((e) => setErr(e.message))}>Export CSV</button>
          <button className="btn" onClick={onBack}>Back to app</button>
        </div>
      </div>
      {err && <p className="form-error" role="alert">{err}</p>}
      {d && (
        <>
          <ul className="admin-tiles">{tiles.map(([l, v]) => <li key={l}><span>{l}</span><strong>{v}</strong></li>)}</ul>
          <section className="admin-card">
            <h2>Audit log</h2>
            <div className="table-wrap">
              <table className="t">
                <thead><tr><th scope="col" style={{ width: "18%" }}>Time</th><th scope="col" style={{ width: "16%" }}>User</th><th scope="col" style={{ width: "34%" }}>Action</th><th scope="col" style={{ width: "32%" }}>Result</th></tr></thead>
                <tbody>
                  {d.audit.length === 0 && <tr><td colSpan={4}>Nothing yet.</td></tr>}
                  {d.audit.map((r) => <tr key={r.id}><td>{fmt(r.at)}</td><td><code>{r.actor}</code></td><td>{r.action}</td><td className={tone(r.result)}>{r.result || "–"}</td></tr>)}
                </tbody>
              </table>
            </div>
          </section>
          <section className="admin-card">
            <h2>Models</h2>
            <div className="table-wrap">
              <table className="t">
                <thead><tr><th scope="col" style={{ width: "30%" }}>Model</th><th scope="col" style={{ width: "24%" }}>Dataset</th><th scope="col" style={{ width: "34%" }}>Test result</th><th scope="col" style={{ width: "12%" }}>Status</th></tr></thead>
                <tbody>
                  {d.models.map((m) => <tr key={m.model}><th scope="row">{m.model}</th><td>{m.dataset}</td><td className={m.result.startsWith("Not") ? "warn" : ""}>{m.result}</td><td>{m.status}</td></tr>)}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </main>
  );
}
