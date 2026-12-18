import { useLayoutEffect, useRef, useState } from "react";
import NextSteps from "./NextSteps.jsx";
import Checkers from "./Checkers.jsx";
import Timeline from "./Timeline.jsx";
import Copilot from "./Copilot.jsx";
import PhotoCheck from "./PhotoCheck.jsx";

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
  if (!items.length) return <p className="empty">Good news: no known breaches.</p>;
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
              {b.explainer && <p className="explainer">{b.explainer}</p>}
              <Chips list={b.data_classes} hot={(d) => b.categories.some((c) => matches(c, d))} />
              {p != null && (
                <div className="crack">
                  <span className="crack-bar" aria-hidden="true"><span style={{ width: `${Math.max(Math.round(p * 100), 4)}%` }} /></span>
                  <span>
                    {b.weak_password_source === "confirmed"
                      ? (p >= 0.5 ? "Password easy to crack (confirmed)" : "Password stored securely (confirmed)")
                      : `Password ${Math.round(p * 100)}% likely easy to crack (AI estimate)`}
                  </span>
                </div>
              )}
              <div className="row-actions">
                {p != null && (
                  b.password_changed
                    ? <button className="btn done" onClick={() => onMark(`password:${b.name}`, false)}>Password changed</button>
                    : <button className="btn" onClick={() => onMark(`password:${b.name}`)}>I've changed it</button>
                )}
                <button className="btn" onClick={() => onDelete(b.title)}>Ask to delete</button>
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

function Chips({ list, hot }) {
  const [all, setAll] = useState(false);
  const sorted = [...list].sort((a, b) => hot(b) - hot(a));
  const shown = all ? sorted : sorted.slice(0, 5);
  return (
    <ul className="chips" aria-label="Data exposed">
      {shown.map((d) => <li key={d} className={hot(d) ? "hot" : ""}>{d}</li>)}
      {sorted.length > 5 && (
        <li className="more"><button className="linkish" onClick={() => setAll(!all)}>{all ? "Less" : `+${sorted.length - 5} more`}</button></li>
      )}
    </ul>
  );
}

const LEVEL = { high: "High risk", mid: "Medium risk", low: "Lower risk" };

function Threats({ scan, go }) {
  const list = scan.threats || [];
  const pw = scan.sources.public_web;
  if (!list.length) return <p className="empty">Nothing attackers could use.</p>;
  return (
    <>
      <p className="source-note">Based on what leaked. Start at the top.</p>
      <ul className="bcards">
        {list.map((t) => (
          <li key={t.id} className={`bcard threat sev-${t.level}`}>
            <div className="bcard-head">
              <div className="bcard-title">
                <h3>{t.title}</h3>
                <div className="bcard-meta">
                  <span>From {t.count} breach{t.count > 1 ? "es" : ""}</span>
                </div>
              </div>
              <span className={`risk-pill ${t.level}`}>{LEVEL[t.level]}</span>
            </div>
            <p className="explainer">{t.what}</p>
            <ul className="fixes" aria-label="What you can do">
              {t.fixes.map((f) => (
                <li key={f.text}>
                  {f.url ? <a href={f.url} target="_blank" rel="noreferrer">{f.text}</a>
                    : f.anchor ? <button className="linkish" onClick={() => go(f.anchor === "checkers" ? "check" : "steps")}>{f.text}</button> : f.text}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
      <div className="help-card">
        <strong>Lost money?</strong> Call <b>1930</b> or report on{" "}
        <a href="https://cybercrime.gov.in" target="_blank" rel="noreferrer">cybercrime.gov.in</a>. Never share an OTP or PIN.
      </div>
      {pw.pastes.length > 0 && <p className="source-note">Found on {pw.pastes.length} paste site{pw.pastes.length > 1 ? "s" : ""}.</p>}
    </>
  );
}

// Places where other apps can read your data. Paths checked against each company's help pages.
const ACCESS = [
  {
    id: "google", name: "Apps using your Google account", logo: "G",
    what: "Sites and apps that can read your Gmail, Drive or contacts.",
    where: "Google Account › Data & privacy › Third-party apps & services",
    url: "https://myaccount.google.com/connections", open: "Open Google",
  },
  {
    id: "facebook", name: "Apps using your Facebook login", logo: "f",
    what: "Old games and sites can still see your profile.",
    where: "Facebook › Settings & privacy › Settings › Apps and websites",
    url: "https://www.facebook.com/", open: "Open Facebook",
  },
  {
    id: "phone", name: "Apps on your phone", logo: "▢",
    what: "Apps that can see your location, contacts or SMS.",
    where: "Android: Settings › Privacy › Permission manager · iPhone: Settings › Privacy & Security",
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
        Old apps can still read your data. Check these three places and remove what you don't use.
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

export default function Sources({ scan, onDelete, onMark, lang, setLang }) {
  const [tab, setTab] = useState("breaches");
  const counts = {
    breaches: scan.sources.breaches.count,
    threats: (scan.threats || []).length,
    apps: ACCESS.length,
  };
  const tabs = [
    ["breaches", "Breaches", counts.breaches],
    ["threats", "Attacks", counts.threats],
    ["apps", "App access", counts.apps],
    ["steps", "Fix it"],
    ["check", "Scam check"],
    ["photo", "Photo check"],
    ["ai", "Ask AI"],
  ];
  const [dir, setDir] = useState("right");
  const tabsRef = useRef(null);
  const pillRef = useRef(null);
  const pick = (id) => {
    const order = tabs.map((t) => t[0]);
    setDir(order.indexOf(id) >= order.indexOf(tab) ? "right" : "left");
    setTab(id);
  };
  const go = (id) => { pick(id); document.getElementById("findings-tabs")?.scrollIntoView({ behavior: "smooth", block: "start" }); };
  // The raised pill slides under the active tab.
  useLayoutEffect(() => {
    const place = () => {
      const btn = tabsRef.current?.querySelector(`#tab-${tab}`);
      if (btn && pillRef.current) {
        pillRef.current.style.width = `${btn.offsetWidth}px`;
        pillRef.current.style.height = `${btn.offsetHeight}px`;
        pillRef.current.style.transform = `translate(${btn.offsetLeft}px, ${btn.offsetTop}px)`;
      }
    };
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [tab]);
  return (
    <section className="sources">
      <div className="tabs" role="tablist" aria-label="Your results" id="findings-tabs" ref={tabsRef}>
        <span className="tab-pill" ref={pillRef} aria-hidden="true" />
        {tabs.map(([id, label, n]) => (
          <button key={id} role="tab" id={`tab-${id}`} aria-selected={tab === id} aria-controls={`panel-${id}`}
            className={tab === id ? "active" : ""} onClick={() => pick(id)}>
            {label}{n != null && <> <span className="count">{n}</span></>}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`panel-${tab}`} key={tab} aria-labelledby={`tab-${tab}`} className={`tabpanel slide-${dir}`}>
        {tab === "breaches" && <><Breaches scan={scan} onDelete={onDelete} onMark={onMark} /><Timeline events={scan.timeline} /></>}
        {tab === "threats" && <Threats scan={scan} go={go} />}
        {tab === "apps" && <Apps />}
        {tab === "steps" && <NextSteps scan={scan} onMark={onMark} onDelete={onDelete} />}
        {tab === "check" && <Checkers lang={lang} />}
        {tab === "photo" && <PhotoCheck />}
        {tab === "ai" && <Copilot scan={scan} lang={lang} setLang={setLang} />}
      </div>
    </section>
  );
}
