import { useEffect, useState } from "react";

// Accounts most people in India use, ordered by how much damage a takeover does.
// Paths checked against each company's own help pages.
const ACCOUNTS = [
  {
    id: "google", name: "Gmail / Google", logo: "G",
    why: "Your email can reset every other password, so start here.",
    path: ["Security", "2-Step Verification", "Get started"],
    url: "https://myaccount.google.com/security", open: "Open Google",
  },
  {
    id: "whatsapp", name: "WhatsApp", logo: "W",
    why: "Stops someone who tricks you out of an SMS code from taking over your chats.",
    path: ["Settings", "Account", "Two-step verification", "Turn on"],
    note: "Do this in the WhatsApp app on your phone. Pick a 6-digit PIN and add your email, so you can reset it if you forget.",
  },
  {
    id: "meta", name: "Instagram & Facebook", logo: "f",
    why: "One setting protects both if they're linked.",
    path: ["Accounts Center", "Password and security", "Two-factor authentication"],
    url: "https://accountscenter.facebook.com/", open: "Open Meta",
  },
  {
    id: "amazon", name: "Amazon", logo: "a",
    why: "Your saved cards and address are behind this login.",
    path: ["Your Account", "Login & security", "Two-Step Verification", "Turn on"],
    url: "https://www.amazon.in/", open: "Open Amazon",
  },
];

const KEY = "el-2fa-done";
const load = () => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; } };

export default function TwoStep({ scan, enabled, onMark }) {
  const [done, setDone] = useState(load);
  const count = ACCOUNTS.filter((a) => done[a.id]).length;
  const leaked = scan.assessment.breaches
    .filter((b) => b.weak_password_probability != null)
    .map((b) => b.title || b.name).slice(0, 6);

  useEffect(() => {
    try { localStorage.setItem(KEY, JSON.stringify(done)); } catch { /* storage off */ }
    const all = count === ACCOUNTS.length;
    if (all !== Boolean(enabled)) onMark("2fa", all);
  }, [done]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = (id) => setDone((d) => ({ ...d, [id]: !d[id] }));

  return (
    <div className="tfa">
      <div className="tfa-progress" aria-live="polite">
        <span className="tfa-bar"><span style={{ width: `${(count / ACCOUNTS.length) * 100}%` }} /></span>
        <strong>{count} of {ACCOUNTS.length} done</strong>
      </div>
      <ul className="tfa-grid">
        {ACCOUNTS.map((a) => (
          <li key={a.id} className={done[a.id] ? "on" : ""}>
            <div className="tfa-head">
              <span className="bcard-logo" aria-hidden="true">{a.logo}</span>
              <div>
                <h4>{a.name}</h4>
                <p>{a.why}</p>
              </div>
            </div>
            <p className="tfa-path"><span>Where:</span> {a.path.join(" › ")}</p>
            {a.note && <p className="fine">{a.note}</p>}
            <div className="row-actions">
              {a.url && <a className="btn" href={a.url} target="_blank" rel="noreferrer">{a.open}</a>}
              <button className={`btn ${done[a.id] ? "done" : "primary"}`} onClick={() => toggle(a.id)} aria-pressed={!!done[a.id]}>
                {done[a.id] ? "Turned on" : "I've turned it on"}
              </button>
            </div>
          </li>
        ))}
      </ul>
      {leaked.length > 0 && (
        <p className="tfa-leaked">
          <strong>Also check the sites whose passwords leaked:</strong> {leaked.join(", ")}.
          In their app, open Settings, then Security, and look for “two-step”, “2FA” or “login OTP”.
        </p>
      )}
    </div>
  );
}
