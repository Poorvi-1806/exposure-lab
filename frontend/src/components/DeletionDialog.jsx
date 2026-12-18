import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";

export default function DeletionDialog({ company, onClose }) {
  const ref = useRef(null);
  const [name, setName] = useState("");
  const [draft, setDraft] = useState(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => { ref.current?.showModal(); }, []);
  useEffect(() => {
    api("/actions/deletion-request", { method: "POST", body: { company, full_name: name } })
      .then(setDraft).catch(() => setDraft(null));
  }, [company, name]);

  const copy = async () => {
    try { await navigator.clipboard.writeText(draft.text); setCopied(true); setTimeout(() => setCopied(false), 2000); } catch { /* ignore */ }
  };
  const [subject, ...rest] = (draft?.text || "").split("\n");
  const mailto = `mailto:?subject=${encodeURIComponent(subject.replace("Subject: ", ""))}&body=${encodeURIComponent(rest.join("\n").trim())}`;

  return (
    <dialog ref={ref} className="dialog" onClose={onClose} aria-labelledby="del-title" data-lenis-prevent>
      <h2 id="del-title">Deletion request to {company}</h2>
      <div className="add-grid">
        <p className="field law-note"><span>Law</span>India's Digital Personal Data Protection Act, 2023 (section 12)</p>
        <label className="field"><span>Your name for the sign-off</span>
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Optional" /></label>
      </div>
      <textarea className="letter" readOnly value={draft?.text || "Drafting..."} rows={16} />
      {draft && <p className="fine">{draft.disclaimer}</p>}
      <div className="row-actions">
        <button className="btn primary" onClick={copy} disabled={!draft}>{copied ? "Copied" : "Copy letter"}</button>
        <a className="btn" href={mailto}>Open in email</a>
        <button className="btn ghost" onClick={() => ref.current?.close()}>Close</button>
      </div>
    </dialog>
  );
}
