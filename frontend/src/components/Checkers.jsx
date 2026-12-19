import { useState } from "react";
import { api, readImage } from "../api.js";

const KINDS = {
  message: { label: "A message", path: "/tools/check-message", field: "text", prob: "scam_probability",
    placeholder: "Paste the message", button: "Check message" },
  link: { label: "A link", path: "/tools/check-link", field: "url", prob: "phishing_probability",
    placeholder: "Paste the link", button: "Check link" },
  screenshot: { label: "A screenshot", path: "/tools/check-screenshot", field: "image", prob: "scam_probability",
    placeholder: "Choose a screenshot", button: "Check screenshot" },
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

function Verdict({ result, kind }) {
  const k = KINDS[kind === "screenshot" ? "message" : kind];
  return (
    <div className={`verdict ${tone(result.verdict)}`} role="status">
      <p className="verdict-line">
        <strong>{cap(result.verdict)}</strong>
        {result.known_site
          ? <span>On our list of well-known sites</span>
          : <span>{Math.round(result[k.prob] * 100)}% {kind === "link" ? "phishing" : "scam"} score{result.decided_by && result.decided_by !== "AI model" && result.decided_by !== "model" ? ` · ${result.decided_by}` : ""}</span>}
      </p>
      {kind !== "link" && result.focus?.length > 0 && (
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
  );
}

function Explain({ text, lang }) {
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const go = async () => {
    setBusy(true); setErr("");
    try { setRes(await api("/ai/explain", { method: "POST", body: { text: text.slice(0, 2000), lang } })); }
    catch (e) { setErr(e.message); } finally { setBusy(false); }
  };
  if (!res) return (
    <div className="row-actions">
      <button className="btn" onClick={go} disabled={busy}>{busy ? "Explaining…" : "Why? Explain with AI"}</button>
      {err && <span className="form-error">{err}</span>}
    </div>
  );
  return (
    <div className="explain glass-note">
      <strong>Why? Explained by AI</strong>
      <p lang={res.status === "ai" ? lang : "en"}>{res.explanation}</p>
      {res.note && <p className="fine">{res.note}</p>}
      <p className="fine">The verdict comes from the trained model. The AI only explains it{res.status !== "ai" ? " (built-in explanation, AI not used)" : ""}.</p>
    </div>
  );
}

export default function Checkers({ lang = "en" }) {
  const [kind, setKind] = useState("message");
  const [value, setValue] = useState("");
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const k = KINDS[kind];

  const [shot, setShot] = useState(null);
  const run = async (e) => {
    e.preventDefault();
    setBusy(true); setErr(""); setResult(null);
    try { setResult(await api(k.path, { method: "POST", body: { [k.field]: kind === "screenshot" ? shot : value }, timeoutMs: 90000 })); }
    catch (e2) { setErr(e2.message); }
    finally { setBusy(false); }
  };
  const pickShot = async (file) => {
    setErr(""); setResult(null);
    try { setShot(file ? await readImage(file, { maxSide: 1800 }) : null); } catch (e2) { setErr(e2.message); }
  };

  return (
    <section className="checkers" id="checkers">
      <p className="source-note">Got a strange SMS or link? Check it before you act.</p>
      <div className="seg" role="radiogroup" aria-label="What to check">
        {Object.entries(KINDS).map(([id, v]) => (
          <button type="button" key={id} role="radio" aria-checked={kind === id} className={kind === id ? "active" : ""}
            onClick={() => { setKind(id); setResult(null); setErr(""); setValue(""); setShot(null); }}>{v.label}</button>
        ))}
      </div>
      <form className="checker-form" onSubmit={run}>
        <label className="field">
          <span className="sr-only">{k.placeholder}</span>
          {kind === "message"
            ? <textarea rows={3} maxLength={2000} required value={value} onChange={(e) => setValue(e.target.value)} placeholder={k.placeholder} />
            : kind === "link"
              ? <input maxLength={2000} required value={value} onChange={(e) => setValue(e.target.value)} placeholder={k.placeholder} />
              : <span className="drop small"><input type="file" accept="image/*" onChange={(e) => pickShot(e.target.files[0])} />
                  <span>{shot ? "Choose another screenshot" : "Choose a WhatsApp or SMS screenshot"}</span></span>}
        </label>
        <button className="btn primary" disabled={busy || (kind === "screenshot" ? !shot : !value.trim())}>{busy ? "Checking..." : k.button}</button>
      </form>
      {busy && kind === "screenshot" && <p className="loading-line">Reading the text in your screenshot. This can take up to 30 seconds.</p>}
      {kind === "screenshot" && shot && <img className="shot-preview" src={shot} alt="Your screenshot" />}
      {err && <p className="form-error" role="alert">{err}</p>}
      {result && kind !== "screenshot" && (
        <>
          <Verdict result={result} kind={kind} />
          {kind === "message" && result.verdict !== "looks normal" && <Explain text={value} lang={lang} />}
        </>
      )}
      {result && kind === "screenshot" && (
        result.readable === false
          ? <div className="verdict warn" role="status"><p className="verdict-line"><strong>Couldn't read enough text</strong></p>
              <p className="fine">{result.message} No verdict is shown, so you're never told "safe" by mistake.</p></div>
          : <>
              <div className="glass-note"><strong>1 · Text read from the picture</strong><p className="shot-text">“{result.text}”</p></div>
              <Verdict result={result.result} kind="screenshot" />
              {result.link && <Verdict result={result.link} kind="link" />}
              {result.result.verdict !== "looks normal" && <Explain text={result.text} lang={lang} />}
            </>
      )}
    </section>
  );
}
