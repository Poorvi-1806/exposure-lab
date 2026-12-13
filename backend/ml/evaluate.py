"""Proof of accuracy: re-score every saved model on its untouched test set.

Run from backend/ (with the virtual environment active):   python -m ml.evaluate

For each model this script
  1. loads the saved model file from ml/artifacts/,
  2. rebuilds the exact same test set from the raw dataset (same cleaning, same seed),
  3. predicts every test example and computes the metrics from scratch,
  4. compares the result with the number written at training time (metrics files).
Nothing is read from the metrics files except for that final comparison.
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit, train_test_split

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.features import feature_matrix, storage_label  # noqa: E402
from app.phishing import host_of, registered_domain  # noqa: E402
from app.sms import template_key  # noqa: E402

DATA, ART, SEED = ROOT / "data", ROOT / "ml" / "artifacts", 42


def score(y, p):
    yhat = (p >= 0.5).astype(int)
    return {"accuracy": accuracy_score(y, yhat), "precision": precision_score(y, yhat, zero_division=0),
            "recall": recall_score(y, yhat, zero_division=0), "f1": f1_score(y, yhat, zero_division=0),
            "roc_auc": roc_auc_score(y, p), "cm": confusion_matrix(y, yhat).tolist(), "n": len(y)}


def saved_accuracy(name):
    f = ART / name
    return json.loads(f.read_text())["test_metrics"]["accuracy"] if f.exists() else None


def three_way(idx, y):
    i_tr, i_tmp = train_test_split(idx, test_size=0.30, stratify=y, random_state=SEED)
    _, i_te = train_test_split(i_tmp, test_size=0.50, stratify=y[i_tmp], random_state=SEED)
    return i_te


def eval_sms():
    f = DATA / "SMSSpamCollection"
    if not f.exists():
        return None, "dataset missing: put SMSSpamCollection in backend/data/"
    raw = pd.read_csv(f, sep="\t", header=None, names=["label", "text"], quoting=csv.QUOTE_NONE, encoding="utf-8")
    raw["spam"] = (raw.label == "spam").astype(int)
    raw["key"] = raw.text.map(template_key)
    conflicting = raw.groupby("key").spam.nunique()
    raw = raw[~raw.key.isin(conflicting[conflicting > 1].index)].drop_duplicates("key").reset_index(drop=True)
    X, y = raw.text.to_numpy(), raw.spam.to_numpy()
    i_te = three_way(np.arange(len(y)), y)
    model = joblib.load(ART / "sms_model.joblib")["model"]
    return score(y[i_te], model.predict_proba(X[i_te])[:, 1]), saved_accuracy("sms_metrics.json")


def eval_phishing():
    f = DATA / "PhiUSIIL_Phishing_URL_Dataset.csv"
    if not f.exists():
        return None, "dataset missing: put PhiUSIIL_Phishing_URL_Dataset.csv in backend/data/"
    raw = pd.read_csv(f, usecols=["URL", "label"])
    raw["phishing"] = 1 - raw["label"]
    raw["host"] = raw.URL.map(host_of)
    per = raw.groupby("host")["phishing"].agg(["min", "max"])
    raw = (raw[~raw.host.isin(per.index[per["min"] != per["max"]]) & (raw.host != "")]
           .drop_duplicates("host").reset_index(drop=True))
    g = raw.host.map(registered_domain).to_numpy()   # exactly as in train_phishing.py
    X, y = raw.URL.to_numpy(), raw.phishing.to_numpy()
    _, i_tmp = next(GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=SEED).split(X, y, g))
    _, b = next(GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=SEED).split(X[i_tmp], y[i_tmp], g[i_tmp]))
    i_te = i_tmp[b]
    model = joblib.load(ART / "phishing_model.joblib")["model"]
    return score(y[i_te], model.predict_proba(X[i_te])[:, 1]), saved_accuracy("phishing_metrics.json")


def eval_breach():
    data = json.loads((DATA / "hibp_breaches.json").read_text(encoding="utf-8"))
    pw = [b for b in data if "Passwords" in (b.get("DataClasses") or []) and not b.get("IsFabricated")]
    known = [(b, storage_label(b.get("Description", ""))) for b in pw]
    known = [(b, lab) for b, lab in known if lab is not None]
    X, y = feature_matrix([b for b, _ in known]), np.array([lab for _, lab in known])
    i_te = three_way(np.arange(len(y)), y)
    model = joblib.load(ART / "model.joblib")["model"]
    return score(y[i_te], model.predict_proba(X[i_te])[:, 1]), saved_accuracy("metrics.json")


def _deep(cfg_name, metrics_name, scorer):
    cfg, met = ART / cfg_name, ART / metrics_name
    if not cfg.exists() or not met.exists():
        return None, "not trained yet (run the matching ml.train_*_dl script)"
    c = json.loads(cfg.read_text())
    res = scorer(c)
    if res is None:
        return None, "dataset missing"
    return res, json.loads(met.read_text())["test_metrics"]["accuracy"]


def _hybrid(c, deep_p, classical_p):
    sel = c["selected"]
    return (deep_p + classical_p) / 2 if sel.startswith("hybrid_") else classical_p if sel.startswith("classical") else deep_p


def eval_sms_deep():
    from app.dl import encode, word_tokens

    def scorer(c):
        f = DATA / "SMSSpamCollection"
        if not f.exists():
            return None
        raw = pd.read_csv(f, sep="\t", header=None, names=["label", "text"], quoting=csv.QUOTE_NONE, encoding="utf-8")
        raw["spam"] = (raw.label == "spam").astype(int)
        raw["key"] = raw.text.map(template_key)
        conflicting = raw.groupby("key").spam.nunique()
        raw = raw[~raw.key.isin(conflicting[conflicting > 1].index)].drop_duplicates("key").reset_index(drop=True)
        X, y = raw.text.to_numpy(), raw.spam.to_numpy()
        i_te = three_way(np.arange(len(y)), y)
        ids = np.array([encode(word_tokens(t), c["vocab"], c["max_len"]) for t in X[i_te]], dtype=np.int64)
        classical = joblib.load(ART / "sms_model.joblib")["model"].predict_proba(X[i_te])[:, 1]
        sel = c["selected"]
        net = sel[len("hybrid_"):].split("+")[0] if sel.startswith("hybrid_") else sel
        deep = _onnx(c["files"][net], ids) if net in c["files"] else classical
        return score(y[i_te], _hybrid(c, deep, classical))
    return _deep("sms_dl.json", "sms_dl_metrics.json", scorer)


def eval_phishing_deep():
    from app.dl import char_vocab, encode_host

    def scorer(c):
        f = DATA / "PhiUSIIL_Phishing_URL_Dataset.csv"
        if not f.exists():
            return None
        raw = pd.read_csv(f, usecols=["URL", "label"])
        raw["phishing"] = 1 - raw["label"]
        raw["host"] = raw.URL.map(host_of)
        per = raw.groupby("host")["phishing"].agg(["min", "max"])
        raw = (raw[~raw.host.isin(per.index[per["min"] != per["max"]]) & (raw.host != "")]
               .drop_duplicates("host").reset_index(drop=True))
        g = raw.host.map(registered_domain).to_numpy()
        X, y = raw.URL.to_numpy(), raw.phishing.to_numpy()
        _, i_tmp = next(GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=SEED).split(X, y, g))
        _, b = next(GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=SEED).split(X[i_tmp], y[i_tmp], g[i_tmp]))
        i_te = i_tmp[b]
        v = char_vocab()
        ids = np.array([encode_host(h, v, c["max_len"]) for h in raw.host.to_numpy()[i_te]], dtype=np.int64)
        classical = joblib.load(ART / "phishing_model.joblib")["model"].predict_proba(X[i_te])[:, 1]
        return score(y[i_te], _hybrid(c, _onnx(c["file"], ids), classical))
    return _deep("phishing_dl.json", "phishing_dl_metrics.json", scorer)


def eval_breach_deep():
    def scorer(c):
        data = json.loads((DATA / "hibp_breaches.json").read_text(encoding="utf-8"))
        pw = [b for b in data if "Passwords" in (b.get("DataClasses") or []) and not b.get("IsFabricated")]
        known = [(b, storage_label(b.get("Description", ""))) for b in pw]
        known = [(b, lab) for b, lab in known if lab is not None]
        X = feature_matrix([b for b, _ in known]).astype(np.float32)
        y = np.array([lab for _, lab in known])
        i_te = three_way(np.arange(len(y)), y)
        classical = joblib.load(ART / "model.joblib")["model"].predict_proba(X[i_te])[:, 1]
        return score(y[i_te], _hybrid(c, _onnx(c["file"], X[i_te]), classical))
    return _deep("breach_dl.json", "breach_dl_metrics.json", scorer)


def _onnx(file, X):
    import onnxruntime as ort
    sess = ort.InferenceSession(str(ART / file), providers=["CPUExecutionProvider"])
    return np.concatenate([sess.run(["prob"], {"x": X[i:i + 4096]})[0] for i in range(0, len(X), 4096)])


def _in_use_breach():
    """The breach model the app actually uses: the deep/hybrid one only if it won on validation."""
    cfg = ART / "breach_dl.json"
    if cfg.exists() and not json.loads(cfg.read_text())["selected"].startswith("classical"):
        return eval_breach_deep
    return eval_breach


def short():
    print("\nAccuracy of the models the app uses (unseen test data, re-scored now):\n")
    for name, fn in (("Scam message checker  ", eval_sms_deep if (ART / "sms_dl.json").exists() else eval_sms),
                     ("Phishing link checker ", eval_phishing_deep if (ART / "phishing_dl.json").exists() else eval_phishing),
                     ("Breach password model ", _in_use_breach())):
        try:
            res, saved = fn()
        except Exception as exc:  # keep going with the others
            print(f"  {name}  could not evaluate ({type(exc).__name__}: {exc})")
            continue
        if res is None:
            print(f"  {name}  skipped: {saved}")
            continue
        ok = saved is not None and abs(saved - res["accuracy"]) < 1e-9
        print(f"  {name}  {res['accuracy'] * 100:6.2f}%   {'(matches training report)' if ok else '(DIFFERS from training report)'}")
    print("\nFor every model and every metric, run:  python -m ml.evaluate --full\n")


def main():
    if "--full" not in sys.argv:
        return short()
    print("\nExposure Lab: re-scoring saved models on their held-out test sets\n")
    rows = []
    for name, fn in (("Scam message checker (classical)", eval_sms),
                     ("Scam message checker (deep learning, in use)", eval_sms_deep),
                     ("Phishing link checker (classical)", eval_phishing),
                     ("Phishing link checker (deep learning, in use)", eval_phishing_deep),
                     ("Breach model (classical)", eval_breach),
                     ("Breach model (deep learning comparison)", eval_breach_deep)):
        t = time.time()
        try:
            res, saved = fn()
        except Exception as exc:  # report, keep going with the other models
            print(f"{name}: could not evaluate ({type(exc).__name__}: {exc})\n")
            continue
        if res is None:
            print(f"{name}: skipped, {saved}\n")
            continue
        match = "n/a" if saved is None else ("OK, matches training report" if abs(saved - res["accuracy"]) < 1e-9
                                             else f"DIFFERS from training report ({saved * 100:.2f}%)")
        print(f"{name}  ({res['n']:,} test examples, {time.time() - t:.1f}s)")
        print(f"  accuracy  {res['accuracy'] * 100:6.2f}%   precision {res['precision']:.3f}   recall {res['recall']:.3f}"
              f"   F1 {res['f1']:.3f}   ROC-AUC {res['roc_auc']:.3f}")
        (tn, fp), (fn_, tp) = res["cm"]
        print(f"  confusion matrix: correct negatives {tn:,}, false alarms {fp:,}, missed {fn_:,}, caught {tp:,}")
        print(f"  check: {match}\n")
        rows.append((name, res["accuracy"]))
    if rows:
        print("Summary")
        for name, acc in rows:
            print(f"  {name:46s} {acc * 100:6.2f}%   {'meets 90% target' if acc >= 0.90 else 'below 90%'}")
        print()


if __name__ == "__main__":
    main()
