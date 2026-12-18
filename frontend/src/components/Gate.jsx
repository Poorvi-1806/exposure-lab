import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import FaceLock from "./FaceLock.jsx";
import HowItWorks from "./HowItWorks.jsx";
import { useReducedMotion } from "../motion.js";

const HEADLINE = "See where your details leaked.";
const MARQUEE = ["Face Lock", "AI explanations in 3 languages", "Photo check", "Scam check from a screenshot",
  "DPDP Act 2023 deletion letters", "Live alerts", "Encrypted storage"];

export default function Gate({ cfg, onVerified }) {
  const [kind, setKind] = useState("email");
  const [value, setValue] = useState("");
  const [sent, setSent] = useState(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [how, setHow] = useState("code");          // "code" | "face"
  const reduced = useReducedMotion();
  const stage = useRef(null);
  // Parallax: the sign-in card tilts and the background light moves with the mouse.
  // Written straight to CSS variables so the page doesn't re-render on every mouse move.
  const onMove = (e) => {
    if (reduced || !stage.current || window.matchMedia("(hover: none)").matches) return;
    stage.current.style.setProperty("--mx", (e.clientX / window.innerWidth - 0.5).toFixed(3));
    stage.current.style.setProperty("--my", (e.clientY / window.innerHeight - 0.5).toFixed(3));
  };
  const [faceOpen, setFaceOpen] = useState(false);
  const codeRef = useRef(null);

  // Magic link: /?magic=...&id=...
  useEffect(() => {
    const p = new URLSearchParams(window.location.search);
    const magic = p.get("magic"), id = p.get("id");
    if (magic && id) {
      api("/auth/verify", { method: "POST", body: { kind: "email", value: id, magic } })
        .then((s) => { window.history.replaceState({}, "", "/"); onVerified(s); })
        .catch((e) => setErr(e.message));
    }
  }, [onVerified]);

  useEffect(() => { if (sent) codeRef.current?.focus(); }, [sent]);

  const send = async (e) => {
    e?.preventDefault();
    setBusy(true); setErr("");
    try {
      setSent(await api("/auth/request", { method: "POST", body: { kind, value } }));
    } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  };

  const verify = async (e, magic) => {
    e?.preventDefault();
    setBusy(true); setErr("");
    try {
      const s = await api("/auth/verify", {
        method: "POST",
        body: { kind, value: sent.sent_to, ...(magic ? { magic } : { code }) },
      });
      onVerified(s);
    } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  };

  return (
    <div className="gate-stage" ref={stage} onMouseMove={onMove}>
    <div className="gate-bg" aria-hidden="true"><span className="blob b1" /><span className="blob b2" /></div>
    <main className="gate">
      <div className="gate-copy">
        <h1 aria-label={HEADLINE}>
          {HEADLINE.split(" ").map((w, i) => (
            <span key={i} className="word-mask" aria-hidden="true"><span className="word" style={{ animationDelay: `${i * 0.08}s` }}>{w}</span></span>
          ))}
        </h1>
        <p>Find your leaks, see the risk, and fix it.</p>
        <p className="muted">We only scan details you prove are yours.</p>
      </div>

      <div className="slab gate-slab tilt">
        <div className="seal-env" aria-hidden="true"><span className="seal-floor" /><span className="seal-body"><span className="seal-flap" /><span className="seal-lock" /></span></div>
        <div className="gate-form">

          <div className="card-head">
            <p className="card-title">Start a private check</p>
            <p className="card-sub">Under a minute</p>
          </div>
        {cfg?.face_lock && !sent && (
          <div className="seg how-seg" role="radiogroup" aria-label="How to sign in">
            {[["code", "Email code"], ["face", "Face Lock"]].map(([id, label]) => (
              <button type="button" key={id} role="radio" aria-checked={how === id} className={how === id ? "active" : ""}
                onClick={() => { setHow(id); setErr(""); if (id === "face") setKind("email"); }}>{label}</button>
            ))}
          </div>
        )}
        {how === "face" && !sent ? (
          <form className="glass-form" onSubmit={(e) => { e.preventDefault(); setErr(""); setFaceOpen(true); }}>
            <label className="field">
              <span>Your email address</span>
              <input type="email" required autoComplete="email" placeholder="you@example.com" value={value} onChange={(e) => setValue(e.target.value)} />
            </label>
            <button className="btn primary" disabled={!value}>Unlock with my face</button>
            <p className="hint glass-note">Uses your laptop camera. Works only if you turned on Face Lock earlier. No camera, or it fails?{" "}
              <button type="button" className="linkish" onClick={() => setHow("code")}>Use an email code instead</button>.</p>
          </form>
        ) : !sent ? (
          <form className="glass-form" onSubmit={send}>
            <div className="seg" role="radiogroup" aria-label="What to verify">
              {["email", "phone"].map((k) => (
                <button type="button" key={k} role="radio" aria-checked={kind === k}
                  className={kind === k ? "active" : ""} onClick={() => { setKind(k); setErr(""); }}>
                  {k === "email" ? "Email" : "Phone number"}
                </button>
              ))}
            </div>
            <label className="field">
              <span>{kind === "email" ? "Your email address" : "Your phone number, with country code"}</span>
              <input
                type={kind === "email" ? "email" : "tel"} required autoComplete={kind === "email" ? "email" : "tel"}
                placeholder={kind === "email" ? "you@example.com" : "+91 98765 43210"}
                value={value} onChange={(e) => setValue(e.target.value)}
              />
            </label>
            <button className="btn primary" disabled={busy || !value}>{busy ? "Sending..." : "Send me a code"}</button>
            {kind === "phone" && (
              <p className="hint glass-note">Demo mode: the code appears on screen.</p>
            )}
            {cfg && !cfg.email_delivery && kind === "email" && (
              <p className="hint glass-note">Demo mode: the code appears on screen.</p>
            )}
          </form>
        ) : (
          <form className="glass-form" onSubmit={verify}>
            <p className="window-addr">{sent.sent_to}</p>
            {sent.delivery === "email" ? (
              <p className="hint glass-note">Code sent. It expires in 10 minutes.</p>
            ) : (
              <div className="demo-code" role="status">
                <span>Your demo code</span>
                <strong>{sent.demo_code}</strong>
              </div>
            )}
            <label className="field">
              <span>6-digit code</span>
              <input ref={codeRef} inputMode="numeric" autoComplete="one-time-code" maxLength={6}
                pattern="[0-9]{6}" required value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
            </label>
            <button className="btn primary" disabled={busy || code.length !== 6}>{busy ? "Checking..." : "Verify and scan"}</button>
            <div className="row-links">
              {sent.demo_magic && (
                <button type="button" className="linkish" onClick={(e) => verify(e, sent.demo_magic)}>Use the magic link instead</button>
              )}
              <button type="button" className="linkish" onClick={send}>Send a new code</button>
              <button type="button" className="linkish" onClick={() => { setSent(null); setCode(""); }}>Change {kind}</button>
            </div>
          </form>
        )}
        {err && <p className="form-error" role="alert">{err}</p>}
        {faceOpen && <FaceLock mode="login" identity={{ kind: "email", value }} onClose={() => setFaceOpen(false)}
          onDone={(s) => { setFaceOpen(false); onVerified(s); }} />}
        </div>
      </div>
    </main>
    <div className="marquee" aria-label="Features">
      <ul className="marquee-track">
        {[...MARQUEE, ...MARQUEE].map((m, i) => <li key={i} aria-hidden={i >= MARQUEE.length}>{m}</li>)}
      </ul>
    </div>
    <HowItWorks />
    </div>
  );
}
