import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";

export default function Gate({ cfg, onVerified }) {
  const [kind, setKind] = useState("email");
  const [value, setValue] = useState("");
  const [sent, setSent] = useState(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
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
    <main className="gate">
      <div className="gate-copy">
        <h1>See where your details leaked.</h1>
        <p>One check across data breaches, what attackers could do with your leaked details, and the apps that can still see your data, with a plain-English fix for each.</p>
        <p className="muted">Verify it's you first. We only scan details you can prove are yours.</p>
      </div>

      <div className="slab gate-slab">
        <div className="seal-env" aria-hidden="true"><span className="seal-floor" /><span className="seal-body"><span className="seal-flap" /><span className="seal-lock" /></span></div>
        <div className="gate-form">

          <div className="card-head">
            <p className="card-title">Start a private check</p>
            <p className="card-sub">Takes under a minute</p>
          </div>
        {!sent ? (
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
              <p className="hint glass-note">Phone codes run in demo mode: no SMS provider is connected, so the code appears on screen.</p>
            )}
            {cfg && !cfg.email_delivery && kind === "email" && (
              <p className="hint glass-note">Email sending isn't set up on this server, so the code will appear on screen (demo mode).</p>
            )}
          </form>
        ) : (
          <form className="glass-form" onSubmit={verify}>
            <p className="window-addr">{sent.sent_to}</p>
            {sent.delivery === "email" ? (
              <p className="hint glass-note">We emailed a 6-digit code and a sign-in link. It expires in 10 minutes.</p>
            ) : (
              <div className="demo-code" role="status">
                <span>Demo mode, no message was sent. Your code is</span>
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
        </div>
      </div>
    </main>
  );
}
