"""Train the scam SMS checker on the SMS Spam Collection v.1.

Dataset : SMS Spam Collection v.1 - T. A. Almeida, J. M. Gómez Hidalgo, A. Yamakami (2011),
          https://archive.ics.uci.edu/dataset/228  (file: SMSSpamCollection, tab-separated)
          Free to use; the authors ask that the DOCENG'11 paper and their page are cited.
Put the file in backend/data/ and run, from backend/:   python -m ml.train_sms

Honesty rules built in:
  * Exact and near-duplicate messages (same text once numbers are normalised) are reduced to
    one copy, so a spam template can't appear in both training and test data.
  * Stratified 70/15/15 split; model and settings picked on validation; test scored once.
  * Baselines reported on the same test set (the majority class alone is ~87%).
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, precision_score,
                             recall_score, roc_auc_score, roc_curve)
from sklearn.model_selection import RepeatedStratifiedKFold, cross_validate, train_test_split
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import FunctionTransformer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.sms import clean_many, template_key  # noqa: E402

DATA = ROOT / "data" / "SMSSpamCollection"
OUT = ROOT / "ml" / "artifacts"
SEED = 42


def metrics(y, p, thr=0.5):
    yhat = (p >= thr).astype(int)
    return {"accuracy": accuracy_score(y, yhat), "precision": precision_score(y, yhat, zero_division=0),
            "recall": recall_score(y, yhat, zero_division=0), "f1": f1_score(y, yhat, zero_division=0),
            "roc_auc": roc_auc_score(y, p), "confusion_matrix": confusion_matrix(y, yhat).tolist(), "n": int(len(y))}


def features(word_ngrams=(1, 2), char=True):
    parts = [("words", TfidfVectorizer(ngram_range=word_ngrams, min_df=1, sublinear_tf=True))]
    if char:
        parts.append(("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True)))
    return Pipeline([("clean", FunctionTransformer(clean_many)), ("tfidf", FeatureUnion(parts))])


def main():
    if not DATA.exists():
        sys.exit(f"Dataset not found: {DATA}\nDownload it from https://archive.ics.uci.edu/dataset/228 "
                 "and put the file SMSSpamCollection in backend/data/")
    OUT.mkdir(parents=True, exist_ok=True)
    raw = pd.read_csv(DATA, sep="\t", header=None, names=["label", "text"], quoting=csv.QUOTE_NONE, encoding="utf-8")
    raw["spam"] = (raw.label == "spam").astype(int)
    raw["key"] = raw.text.map(template_key)
    conflicting = raw.groupby("key").spam.nunique()
    conflicting = conflicting[conflicting > 1].index
    clean = raw[~raw.key.isin(conflicting)].drop_duplicates("key").reset_index(drop=True)
    prep = {"messages": int(len(raw)), "spam": int(raw.spam.sum()), "ham": int((1 - raw.spam).sum()),
            "duplicates_removed": int(len(raw) - len(clean) - raw.key.isin(conflicting).sum()),
            "conflicting_templates_dropped": int(len(conflicting)),
            "unique_messages": int(len(clean)), "unique_spam": int(clean.spam.sum()),
            "unique_ham": int((1 - clean.spam).sum())}
    print("preprocessing:", prep)

    X, y = clean.text.to_numpy(), clean.spam.to_numpy()
    idx = np.arange(len(y))
    i_tr, i_tmp = train_test_split(idx, test_size=0.30, stratify=y, random_state=SEED)
    i_va, i_te = train_test_split(i_tmp, test_size=0.50, stratify=y[i_tmp], random_state=SEED)
    keys = clean.key.to_numpy()
    leak = {"template_overlap_train_test": len(set(keys[i_tr]) & set(keys[i_te])),
            "template_overlap_train_val": len(set(keys[i_tr]) & set(keys[i_va]))}
    print("split:", len(i_tr), len(i_va), len(i_te), "leakage audit:", leak)

    candidates = {
        "complement_nb_words": Pipeline([("f", features((1, 2), char=False)), ("clf", ComplementNB(alpha=0.3))]),
        **{f"logreg_words+chars_C{C}": Pipeline([("f", features()), ("clf", LogisticRegression(C=C, max_iter=3000, class_weight="balanced"))])
           for C in (3.0, 10.0, 30.0)},
    }
    results, fitted = {}, {}
    for name, est in candidates.items():
        t = time.time()
        est.fit(X[i_tr], y[i_tr])
        p = est.predict_proba(X[i_va])[:, 1]
        results[name] = {"validation": metrics(y[i_va], p), "seconds": round(time.time() - t, 1)}
        fitted[name] = est
        v = results[name]["validation"]
        print(f"{name:28s} val_acc={v['accuracy']:.4f} val_f1={v['f1']:.4f} val_auc={v['roc_auc']:.4f}")

    best = max(results, key=lambda k: (results[k]["validation"]["accuracy"], results[k]["validation"]["f1"]))
    print("selected on validation accuracy:", best)
    final = clone(candidates[best]).fit(np.concatenate([X[i_tr], X[i_va]]), np.concatenate([y[i_tr], y[i_va]]))
    p_te = final.predict_proba(X[i_te])[:, 1]
    test = metrics(y[i_te], p_te)

    rng = np.random.default_rng(SEED)
    yhat = (p_te >= 0.5).astype(int)
    boots = [float((yhat[s] == y[i_te][s]).mean()) for s in (rng.integers(0, len(i_te), len(i_te)) for _ in range(2000))]
    ci = [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]

    rcv = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED)
    tv = np.concatenate([i_tr, i_va])
    cvres = cross_validate(clone(candidates[best]), X[tv], y[tv], cv=rcv, scoring=["accuracy", "f1", "roc_auc"])
    repeated_cv = {m: {"mean": float(cvres[f"test_{m}"].mean()), "std": float(cvres[f"test_{m}"].std())}
                   for m in ("accuracy", "f1", "roc_auc")}

    dummy = DummyClassifier(strategy="most_frequent").fit(X[i_tr], y[i_tr])
    baselines = {"majority_class_not_spam": metrics(y[i_te], dummy.predict_proba(X[i_te])[:, 1])}

    report = {
        "task": "Classify an SMS message as scam/spam or legitimate",
        "dataset": {"name": "SMS Spam Collection v.1", "authors": "T. A. Almeida, J. M. Gómez Hidalgo, A. Yamakami (DOCENG'11)",
                    "url": "https://archive.ics.uci.edu/dataset/228",
                    "terms": "Free to use; authors request citation of their paper and page"},
        "preprocessing": prep, "split": {"train": len(i_tr), "validation": len(i_va), "test": len(i_te), "seed": SEED},
        "leakage_audit": leak, "model_selection": results, "selected_model": best,
        "test_metrics": test, "test_accuracy_95ci": ci, "repeated_cv_5x3_trainval": repeated_cv,
        "baselines_test": baselines, "target_90pct_met": test["accuracy"] >= 0.90,
    }
    (OUT / "sms_metrics.json").write_text(json.dumps(report, indent=2, default=float))
    joblib.dump({"model": final, "model_name": best, "test_metrics": test}, OUT / "sms_model.joblib", compress=3)

    ink, accent, paper = "#1E1B16", "#B5432A", "#F5F1E8"
    cm = np.array(test["confusion_matrix"])
    fig, ax = plt.subplots(figsize=(4.4, 3.8), facecolor=paper)
    ax.imshow(cm, cmap="Oranges")
    for (r, c), v in np.ndenumerate(cm):
        ax.text(c, r, str(v), ha="center", va="center", fontsize=16, color="white" if v > cm.max() / 2 else ink)
    ax.set_xticks([0, 1], ["Legitimate", "Scam"]); ax.set_yticks([0, 1], ["Legitimate", "Scam"])
    ax.set_xlabel("Predicted"); ax.set_ylabel("Actual"); ax.set_title("Scam SMS checker: test confusion matrix", fontsize=10)
    fig.tight_layout(); fig.savefig(OUT / "sms_confusion_matrix.png", dpi=180); plt.close(fig)
    fig, ax = plt.subplots(figsize=(4.6, 3.8), facecolor=paper)
    fpr, tpr, _ = roc_curve(y[i_te], p_te)
    ax.plot(fpr, tpr, color=accent, lw=2, label=f"AUC={test['roc_auc']:.4f}")
    ax.plot([0, 1], [0, 1], "--", color="#8A8378", lw=1)
    ax.set_xlabel("False positive rate"); ax.set_ylabel("True positive rate")
    ax.legend(loc="lower right", frameon=False); ax.set_title("Scam SMS checker: test ROC curve", fontsize=10)
    fig.tight_layout(); fig.savefig(OUT / "sms_roc_curve.png", dpi=180); plt.close(fig)

    print(json.dumps({"selected": best, "test": {k: v for k, v in test.items() if k != "confusion_matrix"},
                      "confusion_matrix": test["confusion_matrix"], "test_accuracy_95ci": ci,
                      "repeated_cv": repeated_cv, "baseline_majority_acc": baselines["majority_class_not_spam"]["accuracy"],
                      "target_90pct_met": report["target_90pct_met"]}, indent=1, default=float))


if __name__ == "__main__":
    main()
