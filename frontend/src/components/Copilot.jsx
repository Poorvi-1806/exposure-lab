import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";

const LANGS = [["en", "English"], ["hi", "हिन्दी"], ["kn", "ಕನ್ನಡ"]];
const SUGGEST = [
  "What can someone do with my phone number?",
  "What should I fix first?",
  "Is my email address leaked?",
  "How do I report a scam call?",
];
const PROVIDER = { gemini: "Gemini", groq: "Groq" };

function byline(r) {
  if (!r) return "";
  if (r.status === "ai") return `Written by AI (${PROVIDER[r.provider] || r.provider}) from your results only.`;
  const why = { "no key": "no AI key is set", timeout: "the AI took too long", error: "the AI service had a problem" }[r.status];
  return `Written from built-in answers${why ? ` because ${why}` : ""}.`;
}

export default function Copilot({ scan, lang, setLang }) {
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [q, setQ] = useState("");
  const [thread, setThread] = useState([]);
  const [asking, setAsking] = useState(false);
  const endRef = useRef(null);

  useEffect(() => {
    let live = true;
    setBusy(true); setErr("");
    api("/ai/plan", { method: "POST", body: { lang } })
      .then((p) => live && setPlan(p))
      .catch((e) => live && setErr(e.message))
      .finally(() => live && setBusy(false));
    return () => { live = false; };
  }, [lang, scan?.assessment?.score, scan?.mode]);

  useEffect(() => { endRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [thread]);

  const ask = async (question) => {
    const text = (question ?? q).trim();
    if (!text || asking) return;
    setQ(""); setAsking(true);
    setThread((t) => [...t, { q: text, a: null }]);
    try {
      const r = await api("/ai/ask", { method: "POST", body: { question: text, lang } });
      setThread((t) => t.map((m, i) => (i === t.length - 1 ? { ...m, a: r } : m)));
    } catch (e) {
      setThread((t) => t.map((m, i) => (i === t.length - 1 ? { ...m, a: { answer: e.message, sources: [], error: true } } : m)));
    } finally { setAsking(false); }
  };

  return (
    <section className="copilot" aria-busy={busy}>
      <div className="copilot-head">
        <h2>Your plan, explained by AI</h2>
        <div className="seg" role="radiogroup" aria-label="Language">
          {LANGS.map(([id, label]) => (
            <button type="button" key={id} role="radio" aria-checked={lang === id} lang={id}
              className={lang === id ? "active" : ""} onClick={() => setLang(id)}>{label}</button>
          ))}
        </div>
      </div>
      {err && <p className="form-error" role="alert">{err}</p>}
      {busy && !plan && <p className="loading-line">Writing your plan…</p>}
      {plan && (
        <>
          <p className="copilot-summary" lang={plan.lang}>{plan.summary}</p>
          {plan.note && <p className="glass-note">{plan.note}</p>}
          <ol className="copilot-steps" lang={plan.lang}>
            {plan.steps.map((s, i) => (
              <li key={i}><span>{s.text}</span><span className="src-chip">from: {s.source}</span></li>
            ))}
          </ol>
          <p className="fine">{byline(plan)}</p>
        </>
      )}

      <div className="copilot-chat">
        <h3>Ask about your results</h3>
        <div className="q-chips">
          {SUGGEST.map((s) => <button type="button" key={s} className="q-chip" onClick={() => ask(s)} disabled={asking}>{s}</button>)}
        </div>
        {thread.length > 0 && (
          <ul className="chat" aria-live="polite" data-lenis-prevent>
            {thread.map((m, i) => (
              <li key={i}>
                <p className="bubble me">{m.q}</p>
                {m.a ? (
                  <div className={`bubble ai ${m.a.refused ? "refused" : ""} ${m.a.error ? "err" : ""}`} lang={m.a.status === "ai" ? lang : "en"}>
                    <p>{m.a.answer}</p>
                    {m.a.sources?.length > 0 && <p className="srcs">{m.a.sources.map((s) => <span key={s} className="src-chip">from: {s}</span>)}</p>}
                    {m.a.note && <p className="fine">{m.a.note}</p>}
                  </div>
                ) : <p className="bubble ai typing">Thinking…</p>}
              </li>
            ))}
            <li ref={endRef} aria-hidden="true" />
          </ul>
        )}
        <form className="ask-row" onSubmit={(e) => { e.preventDefault(); ask(); }}>
          <label className="field">
            <span className="sr-only">Your question</span>
            <input value={q} maxLength={400} onChange={(e) => setQ(e.target.value)} placeholder="Type a question about your leaks…" />
          </label>
          <button className="btn primary" disabled={asking || q.trim().length < 2}>Ask</button>
        </form>
        <p className="fine">Your email and phone are replaced with [EMAIL] and [PHONE] before anything goes to the AI. It only uses your results and official Indian guidance, and it refuses off-topic questions. If the AI is slow or offline, you get answers from built-in templates.</p>
      </div>
    </section>
  );
}
