import { useState } from "react";
import { pwnedPasswordCount } from "../api.js";
import TwoStep from "./TwoStep.jsx";

export default function NextSteps({ scan, onMark, onDelete }) {
  const a = scan.assessment;
  const pwBreaches = a.breaches.filter((b) => b.weak_password_probability != null);
  const changed = pwBreaches.filter((b) => b.password_changed).length;
  const [pw, setPw] = useState("");
  const [result, setResult] = useState(null);
  const [checking, setChecking] = useState(false);
  const [company, setCompany] = useState("");

  const check = async (e) => {
    e.preventDefault();
    setChecking(true); setResult(null);
    try {
      const n = await pwnedPasswordCount(pw);
      setResult(n
        ? { bad: true, text: `This password has appeared ${n.toLocaleString()} times in leaked password lists. Don't use it anywhere.` }
        : { bad: false, text: "This password isn't in any known leak. That doesn't make it strong, so keep it long and unique." });
    } catch (e2) { setResult({ bad: true, text: e2.message }); }
    finally { setChecking(false); setPw(""); }
  };

  return (
    <section className="steps" id="steps">
      <h2>What to do next</h2>
      <ol className="step-list">
        <li className={pwBreaches.length && changed === pwBreaches.length ? "complete" : ""}>
          <h3>Change passwords that leaked</h3>
          <p>
            {pwBreaches.length
              ? `${pwBreaches.length} breach${pwBreaches.length > 1 ? "es" : ""} included passwords. You've marked ${changed} as changed. If you reused any of them elsewhere, change those too.`
              : "No leaked passwords found for this check."}
          </p>
          <form className="pw-check" onSubmit={check}>
            <label className="field"><span>Check whether a password has leaked</span>
              <input type="password" autoComplete="off" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="Type a password" /></label>
            <button className="btn" disabled={!pw || checking}>{checking ? "Checking..." : "Check password"}</button>
          </form>
          <p className="fine">Only the first 5 characters of a scrambled version of it are sent, to Pwned Passwords. Your password never leaves this page.</p>
          {result && <p className={`pw-result ${result.bad ? "bad" : "ok"}`} role="status">{result.text}</p>}
        </li>
        <li className={a.two_factor_enabled ? "complete" : ""}>
          <h3>Turn on two-step login</h3>
          <p>After your password, the site also asks for a code from your phone. So a leaked password alone can't get anyone in. Do these four first:</p>
          <TwoStep scan={scan} enabled={a.two_factor_enabled} onMark={onMark} />
        </li>
        <li>
          <h3>Ask companies to delete your data</h3>
          <p>Use a deletion request for services you no longer use, people-search sites that list you, and apps you've disconnected.</p>
          <form className="pw-check" onSubmit={(e) => { e.preventDefault(); if (company.trim()) onDelete(company.trim()); }}>
            <label className="field"><span>Company name</span>
              <input value={company} onChange={(e) => setCompany(e.target.value)} placeholder="e.g. an old shopping site" /></label>
            <button className="btn">Draft a deletion request</button>
          </form>
        </li>
      </ol>
    </section>
  );
}
