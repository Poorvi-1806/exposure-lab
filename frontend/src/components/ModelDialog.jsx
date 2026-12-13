import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";

const pct = (x) => `${(x * 100).toFixed(1)}%`;

export default function ModelDialog({ onClose }) {
  const ref = useRef(null);
  const [m, setM] = useState(null);
  useEffect(() => { ref.current?.showModal(); api("/model").then(setM).catch(() => {}); }, []);

  const t = m?.test_metrics, cv = m?.repeated_cv_5x5_trainval;
  return (
    <dialog ref={ref} className="dialog wide" onClose={onClose} aria-labelledby="model-title">
      <h2 id="model-title">How the risk score and checkers work</h2>
      <p>
        The score adds up points for every place your details turned up. Passwords, card or ID numbers, and home addresses
        count most. Recent leaks count more than old ones. Changing a leaked password or turning on two-step login lowers
        the score. The total is squeezed onto a 0 to 100 scale: under 15 is Safe, under 40 Low, under 70 Moderate, and 70 or
        more High Danger.
      </p>
      <p>
        One part uses machine learning. When a breach leaked passwords, we need to know whether they were stored in an
        easy-to-crack way. If Have I Been Pwned's write-up says, we use that. If not, a model trained on
        {m ? ` ${m.preprocessing.labelled}` : ""} real breaches from the public catalogue estimates the chance.
      </p>
      {m && (
        <>
          <h3>Measured results, reported as they came out</h3>
          <table className="metrics">
            <thead><tr><th>Measurement</th><th>Accuracy</th><th>ROC-AUC</th><th>F1</th></tr></thead>
            <tbody>
              <tr><td>Held-out test set ({t.n} breaches, {m.selected_model})</td><td>{pct(t.accuracy)}</td><td>{t.roc_auc.toFixed(3)}</td><td>{t.f1.toFixed(3)}</td></tr>
              <tr><td>Repeated cross-validation, 25 runs</td><td>{pct(cv.selected_model.accuracy.mean)} ± {pct(cv.selected_model.accuracy.std)}</td><td>{cv.selected_model.roc_auc.mean.toFixed(3)}</td><td>{cv.selected_model.f1.mean.toFixed(3)}</td></tr>
              <tr><td>Baseline: breach year only</td><td>{pct(cv.breach_year_only.accuracy.mean)}</td><td>{cv.breach_year_only.roc_auc.mean.toFixed(3)}</td><td>{cv.breach_year_only.f1.mean.toFixed(3)}</td></tr>
            </tbody>
          </table>
          <p className="fine">
            The test set is small, so its score is optimistic. Cross-validation is the steadier estimate, and on it the model
            is only slightly better than looking at the breach year alone. That's why the app always prefers HIBP's
            published facts and shows model figures as estimates. The 90% accuracy target was {m.target_90pct_met ? "met" : "not met"}.
          </p>
          {(m.sms || m.phishing) && (
            <>
              <h3>The two checkers</h3>
              <table className="metrics">
                <thead><tr><th>Model</th><th>Test accuracy (95% range)</th><th>ROC-AUC</th><th>Always-guess-majority baseline</th></tr></thead>
                <tbody>
                  {m.sms && (
                    <tr><td>Scam message checker ({m.sms.test_metrics.n} test messages)</td>
                      <td>{pct(m.sms.test_metrics.accuracy)} ({pct(m.sms.test_accuracy_95ci[0])} to {pct(m.sms.test_accuracy_95ci[1])})</td>
                      <td>{m.sms.test_metrics.roc_auc.toFixed(3)}</td><td>{pct(m.sms.baselines_test.majority_class_not_spam.accuracy)}</td></tr>
                  )}
                  {m.phishing && (
                    <tr><td>Phishing link checker ({m.phishing.test_metrics.n.toLocaleString()} test websites)</td>
                      <td>{pct(m.phishing.test_metrics.accuracy)} ({pct(m.phishing.test_accuracy_95ci[0])} to {pct(m.phishing.test_accuracy_95ci[1])})</td>
                      <td>{m.phishing.test_metrics.roc_auc.toFixed(3)}</td><td>{pct(m.phishing.baselines_test.majority_class.accuracy)}</td></tr>
                  )}
                </tbody>
              </table>
              <p className="fine">
                The link checker judges only the website name. In its training data every safe link starts with "https://www." and has
                nothing after the name, so using the whole link would score about 99% by learning that shortcut, and fail on real links.
              </p>
            </>
          )}
          <p className="fine">Data: <a href="https://haveibeenpwned.com/api/v3/breaches" target="_blank" rel="noreferrer">HIBP breach catalogue</a>, {m.dataset.license}.</p>
        </>
      )}
      <div className="row-actions"><button className="btn primary" onClick={() => ref.current?.close()}>Close</button></div>
    </dialog>
  );
}
