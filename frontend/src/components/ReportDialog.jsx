import { useEffect, useRef, useState } from "react";
import { session } from "../api.js";

// Shows the real PDF report first; download only if the user wants it.
export default function ReportDialog({ onClose }) {
  const ref = useRef(null);
  const [url, setUrl] = useState(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    ref.current?.showModal();
    let made = null;
    const s = session.get();
    fetch("/api/report.pdf", { headers: s?.token ? { Authorization: `Bearer ${s.token}` } : {} })
      .then(async (r) => {
        if (!r.ok) {
          let msg = `Couldn't make the report (${r.status})`;
          try { msg = (await r.json()).detail || msg; } catch { /* not JSON */ }
          throw new Error(msg);
        }
        made = URL.createObjectURL(await r.blob());
        setUrl(made);
      })
      .catch((e) => setErr(e.message));
    return () => { if (made) URL.revokeObjectURL(made); };
  }, []);

  return (
    <dialog ref={ref} className="dialog wide report-dialog" onClose={onClose} aria-labelledby="rp-title" data-lenis-prevent>
      <div className="drawer-head">
        <h2 id="rp-title">Report preview</h2>
        <div className="row-actions">
          {url && <a className="btn primary" href={url} download="Exposure_Lab_report.pdf">Download PDF</a>}
          {url && <a className="btn" href={url} target="_blank" rel="noreferrer">Open in new tab</a>}
          <button className="btn ghost" onClick={() => ref.current?.close()}>Close</button>
        </div>
      </div>
      {err && <p className="form-error" role="alert">{err}</p>}
      {!url && !err && <p className="loading-line">Making your report…</p>}
      {url && <iframe className="report-frame" src={url} title="Your report (PDF)" />}
      {url && <p className="fine">Can't see the preview on your phone? Use Open in new tab.</p>}
    </dialog>
  );
}
