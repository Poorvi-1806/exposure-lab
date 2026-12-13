import { useState } from "react";
import { api } from "../api.js";

const KINDS = {
  message: { label: "A message", path: "/tools/check-message", field: "text", prob: "scam_probability",
    placeholder: "Paste the message", button: "Check message" },
  link: { label: "A link", path: "/tools/check-link", field: "url", prob: "phishing_probability",
    placeholder: "Paste the link", button: "Check link" },
};
const tone = (v) => (v.startsWith("likely") ? "bad" : v === "suspicious" ? "warn" : "ok");
const cap = (v) => v[0].toUpperCase() + v.slice(1);

const MODEL_NAMES = {
  "hybrid_transformer_encoder+classical": "Transformer + TF-IDF hybrid",
  "hybrid_bilstm_attention+classical": "BiLSTM + TF-IDF hybrid",
  transformer_encoder: "Transformer", bilstm_attention: "BiLSTM with attention",
  char_cnn: "Character CNN", "hybrid_char_cnn+classical": "Character CNN + TF-IDF hybrid",
};
const modelName = (n) => (n ? `Model: ${MODEL_NAMES[n] || n.replace(/_/g, " ")}` : "");

export default function Checkers() {
  const [kind, setKind] = useState("message");
  const [value, setValue] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const k = KINDS[kind];

  const run = async (e) => {
    e.preventDefault();
    setBusy(true); setErr(""); setResult(null);
    try { setResult(await api(k.path, { method: "POST", body: { [k.field]: value } })); }
    catch (e2) { setErr(e2.message); }
    finally { setBusy(false); }
  };

  return (
    <section className="checkers" id="checkers">
      <p className="source-note">Got a strange SMS or link? Check it before you act.</p>
      <div className="seg" role="radiogroup" aria-label="What to check">
        {Object.entries(KINDS).map(([id, v]) => (
          <button type="button" key={id} role="radio" aria-checked={kind === id} className={kind === id ? "active" : ""}
            onClick={() => { setKind(id); setResult(null); setErr(""); setValue(""); }}>{v.label}</button>
        ))}
      </div>
      <form className="checker-form" onSubmit={run}>
        <label className="field">
          <span className="sr-only">{k.placeholder}</span>
          {kind === "message"
            ? <textarea rows={3} maxLength={2000} required value={value} onChange={(e) => setValue(e.target.value)} placeholder={k.placeholder} />
            : <input maxLength={2000} required value={value} onChange={(e) => setValue(e.target.value)} placeholder={k.placeholder} />}
        </label>
        <button className="btn primary" disabled={busy || !value.trim()}>{busy ? "Checking..." : k.button}</button>
      </form>
      {err && <p className="form-error" role="alert">{err}</p>}
      {result && (
        <div className={`verdict ${tone(result.verdict)}`} role="status">
          <p className="verdict-line">
            <strong>{cap(result.verdict)}</strong>
            {result.known_site
              ? <span>On our list of well-known sites</span>
              : <span>{Math.round(result[k.prob] * 100)}% {kind === "message" ? "scam" : "phishing"} score{result.decided_by && result.decided_by !== "AI model" && result.decided_by !== "model" ? ` · ${result.decided_by}` : ""}</span>}
          </p>
          {kind === "message" && result.focus?.length > 0 && (
            <p className="ai-focus"><span>AI focused on</span>{result.focus.map((f) => <mark key={f.token}>{f.label}</mark>)}</p>
          )}
          {kind === "link" && result.website && (
            <p className="ai-focus"><span>{result.focus ? "AI focused on" : "Website"}</span>
              <code>{result.focus ? <>{result.website.slice(-64).slice(0, result.focus.start)}<mark>{result.website.slice(-64).slice(result.focus.start, result.focus.end)}</mark>{result.website.slice(-64).slice(result.focus.end)}</> : result.website}</code>
            </p>
          )}
          {result.red_flags.length > 0 && (
            <ul className="plain">{result.red_flags.map((f) => <li key={f}>{f}</li>)}</ul>
          )}
          <p className="fine">{result.note} <span className="model-tag">{modelName(result.model?.name)}</span></p>
        </div>
      )}
    </section>
  );
}
