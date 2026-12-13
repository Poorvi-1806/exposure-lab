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
const isDeep = (n) => !n.startsWith("classical");
const TASKS = [["sms", "Scam messages"], ["phishing", "Phishing links"], ["breach", "Password storage"]];

export default function ModelDialog({ onClose }) {
  const ref = useRef(null);
  const [m, setM] = useState(null);
  useEffect(() => { ref.current?.showModal(); api("/model").then(setM).catch(() => {}); }, []);
  const deep = m?.deep || {};

  return (
    <dialog ref={ref} className="dialog wide" onClose={onClose} aria-labelledby="model-title">
      <h2 id="model-title">How it works</h2>
      <p>
        Each leak adds points: passwords, ID numbers and addresses count most, and recent leaks count more. The total maps
        to 0–100: under 15 Safe, under 40 Low, under 70 Moderate, 70+ High Danger.
      </p>
      {m && Object.keys(deep).length > 0 && (
        <>
          <h3>Deep learning vs classical models</h3>
          <table className="metrics">
            <thead><tr><th>Task</th><th>Model</th><th>Validation</th><th>Test</th></tr></thead>
            <tbody>
              {TASKS.filter(([k]) => deep[k]).flatMap(([k, label]) =>
                deep[k].candidates.map((c, i) => (
                  <tr key={k + c.name} className={c.name === deep[k].selected ? "in-use" : ""}>
                    <td>{i === 0 ? label : ""}</td>
                    <td>{nice(c.name)} {isDeep(c.name) && <span className="tag">deep</span>} {c.name === deep[k].selected && <span className="tag use">in use</span>}</td>
                    <td>{pct(c.validation)}</td><td>{pct(c.test)}</td>
                  </tr>
                )))}
            </tbody>
          </table>
          <p className="fine">
            Picked on validation data; each test score measured once. Reproduce with <code>python -m ml.evaluate</code>.
          </p>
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
