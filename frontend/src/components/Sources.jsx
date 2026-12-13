import { useState } from "react";

const fmtDate = (d) => {
  if (!d) return "";
  const dt = new Date(d.slice(0, 10) + "T00:00:00");
  return isNaN(dt) ? d : dt.toLocaleDateString(undefined, { month: "short", year: "numeric" });
};
const fmtNum = (n) => (n ?? 0).toLocaleString();

function Breaches({ scan, onDelete, onMark }) {
  const src = scan.sources.breaches;
  const items = scan.assessment.breaches;
  if (src.status !== "ok") return <p className="empty">{src.note}</p>;
  if (!items.length) return <p className="empty">Good news: this address isn't in any known breach. We'll keep checking if monitoring is on.</p>;
  return (
    <>
      <p className="source-note">{src.note}</p>
      <ul className="bcards">
        {items.map((b) => {
          const p = b.weak_password_probability;
          const cats = b.categories;
          const sev = (p != null && p >= 0.5) || cats.includes("financial_ids") || cats.includes("account_secrets") ? "high"
            : p != null || cats.includes("home_address") || cats.includes("phone_numbers") ? "mid" : "low";
          return (
            <li key={b.name} className={`bcard sev-${sev}`}>
              <div className="bcard-head">
                <span className="bcard-logo" aria-hidden="true">{(b.title || b.name).trim()[0]}</span>
                <div className="bcard-title">
                  <h3>{b.title}</h3>
                  <div className="bcard-meta">
                    <span>{fmtDate(b.breach_date)}</span>
                    <span>{fmtNum(b.pwn_count)} accounts</span>
                    {b.domain && <span>{b.domain}</span>}
                  </div>
                </div>
                <span className={`risk-pill ${sev}`}>{sev === "high" ? "High risk" : sev === "mid" ? "Medium risk" : "Lower risk"}</span>
              </div>
              <p className="explainer">{b.explainer}</p>
              <ul className="chips" aria-label="Data exposed">
                {b.data_classes.map((d) => <li key={d} className={b.categories.some((c) => matches(c, d)) ? "hot" : ""}>{d}</li>)}
              </ul>
              {p != null && (
                <div className="crack">
                  <span className="crack-bar" aria-hidden="true"><span style={{ width: `${Math.max(Math.round(p * 100), 4)}%` }} /></span>
                  <span>
                    {b.weak_password_source === "confirmed"
                      ? (p >= 0.5 ? "Easy-to-crack storage, confirmed by HIBP" : "Strong storage, confirmed by HIBP")
                      : `Model estimate: ${Math.round(p * 100)}% chance of easy-to-crack storage`}
                  </span>
                </div>
              )}
              <div className="row-actions">
                {p != null && (
                  b.password_changed
                    ? <button className="btn done" onClick={() => onMark(`password:${b.name}`, false)}>Password changed</button>
                    : <button className="btn" onClick={() => onMark(`password:${b.name}`)}>I've changed it</button>
                )}
                <button className="btn" onClick={() => onDelete(b.title)}>Draft a deletion request</button>
              </div>
            </li>
          );
        })}
      </ul>
    </>
  );
}

const matches = (cat, dc) => {
  const d = dc.toLowerCase();
  return {
    passwords: d === "passwords", phone_numbers: d.includes("phone"), home_address: d.includes("physical address") || d.includes("latitude"),
    financial_ids: /credit card|bank account|passport|government issued|social security|tax|payment histor|credit status/.test(d),
    account_secrets: /password hints|security questions|auth tokens/.test(d), birth_date: d.includes("dates of birth"),
  }[cat];
};

const LEVEL = { high: "High risk", mid: "Medium risk", low: "Lower risk" };

function Threats({ scan }) {
  const list = scan.threats || [];
  const pw = scan.sources.public_web;
  if (!list.length) return <p className="empty">Nothing leaked that attackers could use against you. We'll keep checking if monitoring is on.</p>;
  return (
    <>
      <p className="source-note">Worked out from the data that leaked about you. Start with the first card.</p>
      <ul className="bcards">
        {list.map((t) => (
          <li key={t.id} className={`bcard threat sev-${t.level}`}>
            <div className="bcard-head">
              <div className="bcard-title">
                <h3>{t.title}</h3>
                <div className="bcard-meta">
                  <span>{t.count} breach{t.count > 1 ? "es" : ""}: {t.from.join(", ")}{t.count > t.from.length ? "..." : ""}</span>
                </div>
              </div>
              <span className={`risk-pill ${t.level}`}>{LEVEL[t.level]}</span>
            </div>
            <p className="explainer">{t.what}</p>
            <ul className="fixes" aria-label="What you can do">
              {t.fixes.map((f) => (
                <li key={f.text}>
                  {f.url ? <a href={f.url} target="_blank" rel="noreferrer">{f.text}</a>
                    : f.anchor ? <a href={`#${f.anchor}`}>{f.text}</a> : f.text}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
      <div className="help-card">
        <strong>Already lost money?</strong> Call the national cybercrime helpline <b>1930</b> straight away, or report it on{" "}
        <a href="https://cybercrime.gov.in" target="_blank" rel="noreferrer">cybercrime.gov.in</a>.
      </div>
      <p className="source-note">Paste sites: {pw.pastes.length ? `${pw.pastes.length} found. ` : ""}{pw.paste_note}</p>
    </>
  );
}

// Places where other apps can read your data. Paths checked against each company's help pages.
const ACCESS = [
  {
    id: "google", name: "Apps using your Google account", logo: "G",
    what: "Sites you signed into with Google, and apps that can read your Gmail, Drive, Photos or contacts.",
    where: "Google Account › Data & privacy › Third-party apps & services",
    url: "https://myaccount.google.com/connections", open: "Open Google",
  },
  {
    id: "facebook", name: "Apps using your Facebook login", logo: "f",
    what: "Quizzes, games and sites you logged into with Facebook. Old ones can still see your profile.",
    where: "Facebook › Settings & privacy › Settings › Apps and websites",
    url: "https://www.facebook.com/", open: "Open Facebook",
  },
  {
    id: "phone", name: "Apps on your phone", logo: "▢",
    what: "Apps allowed to see your location, contacts, SMS, camera or files.",
    where: "Android: Settings › Security and privacy › Privacy › Permission manager. iPhone: Settings › Privacy & Security.",
    note: "Menu names differ a little between phone brands.",
  },
];
const ACCESS_KEY = "el-access-done";

function Apps() {
  const [done, setDone] = useState(() => { try { return JSON.parse(localStorage.getItem(ACCESS_KEY)) || {}; } catch { return {}; } });
  const toggle = (id) => setDone((d) => {
    const n = { ...d, [id]: !d[id] };
    try { localStorage.setItem(ACCESS_KEY, JSON.stringify(n)); } catch { /* storage off */ }
    return n;
  });
  const count = ACCESS.filter((a) => done[a.id]).length;
  return (
    <>
      <p className="source-note">
        Every app you once allowed in can keep reading your data, even if you stopped using it, and those companies get
        breached too. Nobody can list these for you from outside, so here are the three places to look. Remove anything you
        don't recognise or haven't used in a year.
      </p>
      <p className="access-progress"><strong>{count} of {ACCESS.length} checked</strong></p>
      <ul className="access-list">
        {ACCESS.map((a) => (
          <li key={a.id} className={done[a.id] ? "on" : ""}>
            <span className="bcard-logo" aria-hidden="true">{a.logo}</span>
            <div className="access-body">
              <h3>{a.name}</h3>
              <p>{a.what}</p>
              <p className="tfa-path"><span>Where:</span> {a.where}</p>
              {a.note && <p className="fine">{a.note}</p>}
            </div>
            <div className="access-actions">
              {a.url && <a className="btn" href={a.url} target="_blank" rel="noreferrer">{a.open}</a>}
              <button className={`btn ${done[a.id] ? "done" : "primary"}`} onClick={() => toggle(a.id)} aria-pressed={!!done[a.id]}>
                {done[a.id] ? "Checked" : "I've checked it"}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

export default function Sources({ scan, onChange, onDelete, onMark }) {
  const [tab, setTab] = useState("breaches");
  const counts = {
    breaches: scan.sources.breaches.count,
    threats: (scan.threats || []).length,
    apps: ACCESS.length,
  };
  const tabs = [
    ["breaches", "Data breaches", counts.breaches],
    ["threats", "What attackers can do", counts.threats],
    ["apps", "Apps with access", counts.apps],
  ];
  return (
    <section className="sources">
      <div className="tabs" role="tablist" aria-label="Where your data was found">
        {tabs.map(([id, label, n]) => (
          <button key={id} role="tab" id={`tab-${id}`} aria-selected={tab === id} aria-controls={`panel-${id}`}
            className={tab === id ? "active" : ""} onClick={() => setTab(id)}>
            {label} <span className="count">{n}</span>
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="tabpanel">
        {tab === "breaches" && <Breaches scan={scan} onDelete={onDelete} onMark={onMark} />}
        {tab === "threats" && <Threats scan={scan} />}
        {tab === "apps" && <Apps />}
      </div>
    </section>
  );
}
