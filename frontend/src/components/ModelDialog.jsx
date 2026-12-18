import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";

const pct = (x) => (x == null ? "–" : `${(x * 100).toFixed(1)}%`);
const NAMES = {
  transformer_encoder: "Transformer", bilstm_attention: "BiLSTM + attention", char_cnn: "Character CNN", mlp: "Neural network (MLP)",
  classical_tfidf_logreg: "TF-IDF + logistic regression", classical_char_tfidf_logreg: "TF-IDF + logistic regression",
  "hybrid_transformer_encoder+classical": "Transformer + TF-IDF", "hybrid_bilstm_attention+classical": "BiLSTM + TF-IDF",
  "hybrid_char_cnn+classical": "Character CNN + TF-IDF", "hybrid_mlp+classical": "MLP + tree model",
};
const nice = (n) => NAMES[n] || n.replace(/^classical_/, "").replace(/_/g, " ");
const TASKS = [["sms", "Scam messages"], ["phishing", "Phishing links"], ["breach", "Password storage"]];

export default function ModelDialog({ onClose }) {
  const ref = useRef(null);
  const [m, setM] = useState(null);
  useEffect(() => { ref.current?.showModal(); api("/model").then(setM).catch(() => {}); }, []);
  const deep = m?.deep || {};

  return (
    <dialog ref={ref} className="dialog wide" onClose={onClose} aria-labelledby="model-title" data-lenis-prevent>
      <h2 id="model-title">How it works</h2>
      <p>
        Each leak adds points: passwords, ID numbers and addresses count most, and recent leaks count more. The total maps
        to 0–100: under 15 Safe, under 40 Low, under 70 Moderate, 70+ High Danger.
      </p>
      {m && Object.keys(deep).length > 0 && (
        <>
          <h3>Accuracy</h3>
          <ul className="acc-list">
            {TASKS.filter(([k]) => deep[k] && k !== "breach").map(([k, label]) => {
              const sel = deep[k].candidates.find((c) => c.name === deep[k].selected);
              return (
                <li key={k}>
                  <span className="acc-num">{pct(sel?.test)}</span>
                  <span><strong>{label}</strong><br /><span className="fine">{nice(deep[k].selected)}</span></span>
                </li>
              );
            })}
          </ul>
          <p className="fine">Measured once on unseen test data. Reproduce with <code>python -m ml.evaluate</code>.</p>
        </>
      )}
      {m && (
        <p className="fine">
          Data: <a href="https://haveibeenpwned.com/api/v3/breaches" target="_blank" rel="noreferrer">HIBP</a>,
          SMS Spam Collection and PhiUSIIL (UCI).
        </p>
      )}
      <div className="row-actions"><button className="btn primary" onClick={() => ref.current?.close()}>Close</button></div>
    </dialog>
  );
}
