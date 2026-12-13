"""Train the phishing website checker on the PhiUSIIL Phishing URL Dataset.

Dataset : PhiUSIIL Phishing URL (Website), Prasad & Chandra (2024), UCI ML Repository id 967
          https://archive.ics.uci.edu/dataset/967  -> PhiUSIIL_Phishing_URL_Dataset.csv
Put the CSV in backend/data/ and run, from backend/:   python -m ml.train_phishing

Honesty rules built in:
  * Only the URL column is used; the dataset's page-content columns can't be computed
    for a link the user pastes, and several are derived from the URL itself.
  * The model sees the website name (host) only. In this dataset every legitimate URL is a
    bare homepage starting "https://www.", so scheme, "www." and path are label shortcuts.
  * One row per website; hosts listed under both labels are dropped.
  * Train/validation/test are split by registered domain, so no site is in two splits.
  * Model choice and C are picked on validation; the test set is scored once.
"""
from __future__ import annotations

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
from lightgbm import LGBMClassifier
from sklearn.base import clone
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, precision_score,
                             recall_score, roc_auc_score, roc_curve)
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.phishing import (LEXICAL_NAMES, host_of, hosts_many, lexical_matrix,  # noqa: E402
                          registered_domain)

DATA = ROOT / "data" / "PhiUSIIL_Phishing_URL_Dataset.csv"
OUT = ROOT / "ml" / "artifacts"
SEED = 42


def metrics(y, p, thr=0.5):
    yhat = (p >= thr).astype(int)
    return {"accuracy": accuracy_score(y, yhat), "precision": precision_score(y, yhat, zero_division=0),
            "recall": recall_score(y, yhat, zero_division=0), "f1": f1_score(y, yhat, zero_division=0),
            "roc_auc": roc_auc_score(y, p), "confusion_matrix": confusion_matrix(y, yhat).tolist(), "n": int(len(y))}


def tld_of(urls):
    return np.array([[h.rsplit(".", 1)[-1] if "." in h else ""] for h in hosts_many(urls)])


def main():
    if not DATA.exists():
        sys.exit(f"Dataset not found: {DATA}\nDownload it from https://archive.ics.uci.edu/dataset/967 "
                 "and put PhiUSIIL_Phishing_URL_Dataset.csv in backend/data/")
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    raw = pd.read_csv(DATA, usecols=["URL", "label"])
    raw["phishing"] = 1 - raw["label"]          # dataset: 1 = legitimate, 0 = phishing

    shortcut_acc = float(((~raw.URL.str.lower().str.startswith("https://www.")).astype(int) == raw.phishing).mean())

    raw["host"] = raw.URL.map(host_of)
    per_host = raw.groupby("host")["phishing"].agg(["min", "max", "size"])
    conflicting = per_host.index[per_host["min"] != per_host["max"]]
    clean = (raw[~raw.host.isin(conflicting) & (raw.host != "")]
             .drop_duplicates("host").reset_index(drop=True))
    clean["group"] = clean.host.map(registered_domain)   # ml/evaluate.py must match this
    prep = {"rows": int(len(raw)), "phishing_rows": int(raw.phishing.sum()),
            "unique_hosts": int(raw.host.nunique()), "conflicting_hosts_dropped": int(len(conflicting)),
            "training_hosts": int(len(clean)), "phishing_hosts": int(clean.phishing.sum()),
            "legitimate_hosts": int((1 - clean.phishing).sum()), "registered_domains": int(clean.group.nunique()),
            "shortcut_rule_accuracy_raw_urls": shortcut_acc}
    print("preprocessing:", prep)

    X, y, g = clean.URL.to_numpy(), clean.phishing.to_numpy(), clean.group.to_numpy()
    gss = GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=SEED)
    i_tr, i_tmp = next(gss.split(X, y, g))
    gss2 = GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=SEED)
    a, b = next(gss2.split(X[i_tmp], y[i_tmp], g[i_tmp]))
    i_va, i_te = i_tmp[a], i_tmp[b]
    leak = {"group_overlap_train_test": len(set(g[i_tr]) & set(g[i_te])),
            "group_overlap_train_val": len(set(g[i_tr]) & set(g[i_va])),
            "host_overlap_train_test": len(set(clean.host[i_tr]) & set(clean.host[i_te])),
            "uses_scheme_www_or_path": False, "uses_page_content_columns": False}
    print("split:", len(i_tr), len(i_va), len(i_te), "leakage audit:", leak)

    def text_lex(C):
        feats = FeatureUnion([
            ("chars", Pipeline([("host", FunctionTransformer(hosts_many)),
                                ("tfidf", TfidfVectorizer(analyzer="char", ngram_range=(2, 5), min_df=3,
                                                          max_features=300_000, sublinear_tf=True, dtype=np.float32))])),
            ("lexical", Pipeline([("lex", FunctionTransformer(lexical_matrix)), ("scale", StandardScaler())])),
        ])
        return Pipeline([("features", feats), ("clf", LogisticRegression(C=C, max_iter=3000, solver="liblinear"))])

    def lex_gbm(n, leaves, lr):
        return Pipeline([("lex", FunctionTransformer(lexical_matrix)),
                         ("clf", LGBMClassifier(n_estimators=n, num_leaves=leaves, learning_rate=lr,
                                                subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
                                                random_state=SEED, verbose=-1, n_jobs=2))])

    candidates = {f"char_tfidf_logreg_C{C}": text_lex(C) for C in (0.5, 2.0, 8.0)}
    candidates.update({f"lexical_lightgbm_{n}x{l}": lex_gbm(n, l, 0.05) for n, l in ((400, 31), (800, 63))})

    results, fitted = {}, {}
    for name, est in candidates.items():
        t = time.time()
        est.fit(X[i_tr], y[i_tr])
        p = est.predict_proba(X[i_va])[:, 1]
        results[name] = {"validation": metrics(y[i_va], p), "seconds": round(time.time() - t, 1)}
        fitted[name] = est
        print(f"{name:30s} val_acc={results[name]['validation']['accuracy']:.4f} "
              f"val_auc={results[name]['validation']['roc_auc']:.4f} ({results[name]['seconds']}s)")

    best = max(results, key=lambda k: results[k]["validation"]["accuracy"])
    print("selected on validation accuracy:", best)
    final = clone(candidates[best]).fit(np.concatenate([X[i_tr], X[i_va]]), np.concatenate([y[i_tr], y[i_va]]))
    p_te = final.predict_proba(X[i_te])[:, 1]
    test = metrics(y[i_te], p_te)

    # 95% bootstrap interval for test accuracy (resamples the test predictions only)
    rng = np.random.default_rng(SEED)
    yhat = (p_te >= 0.5).astype(int)
    boots = [float((yhat[s] == y[i_te][s]).mean()) for s in (rng.integers(0, len(i_te), len(i_te)) for _ in range(1000))]
    ci = [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]

    # baselines on the same test set
    dummy = DummyClassifier(strategy="most_frequent").fit(X[i_tr], y[i_tr])
    tld_lr = Pipeline([("tld", FunctionTransformer(tld_of)), ("oh", OneHotEncoder(handle_unknown="ignore")),
                       ("clf", LogisticRegression(max_iter=2000))]).fit(X[i_tr], y[i_tr])
    baselines = {"majority_class": metrics(y[i_te], dummy.predict_proba(X[i_te])[:, 1]),
                 "tld_only_logreg": metrics(y[i_te], tld_lr.predict_proba(X[i_te])[:, 1])}

    report = {
        "task": "Predict whether a website name (host) is a phishing site, from the link text only",
        "dataset": {"name": "PhiUSIIL Phishing URL (Website)", "authors": "A. Prasad, S. Chandra (2024), Computers & Security",
                    "url": "https://archive.ics.uci.edu/dataset/967", "columns_used": ["URL", "label"]},
        "preprocessing": prep, "split": {"train": len(i_tr), "validation": len(i_va), "test": len(i_te),
                                         "method": "GroupShuffleSplit by registered domain", "seed": SEED},
        "leakage_audit": leak, "lexical_features": LEXICAL_NAMES, "model_selection": results,
        "selected_model": best, "test_metrics": test, "test_accuracy_95ci": ci,
        "baselines_test": baselines, "target_90pct_met": test["accuracy"] >= 0.90,
        "train_seconds_total": round(time.time() - t0, 1),
    }
    (OUT / "phishing_metrics.json").write_text(json.dumps(report, indent=2, default=float))
    joblib.dump({"model": final, "model_name": best, "test_metrics": test}, OUT / "phishing_model.joblib", compress=3)

    ink, accent, paper = "#1E1B16", "#B5432A", "#F5F1E8"
    cm = np.array(test["confusion_matrix"])
    fig, ax = plt.subplots(figsize=(4.4, 3.8), facecolor=paper)
    ax.imshow(cm, cmap="Oranges")
    for (r, c), v in np.ndenumerate(cm):
        ax.text(c, r, f"{v:,}", ha="center", va="center", fontsize=14, color="white" if v > cm.max() / 2 else ink)
    ax.set_xticks([0, 1], ["Legitimate", "Phishing"]); ax.set_yticks([0, 1], ["Legitimate", "Phishing"])
    ax.set_xlabel("Predicted"); ax.set_ylabel("Actual"); ax.set_title("Phishing checker: test confusion matrix", fontsize=10)
    fig.tight_layout(); fig.savefig(OUT / "phishing_confusion_matrix.png", dpi=180); plt.close(fig)
    fig, ax = plt.subplots(figsize=(4.6, 3.8), facecolor=paper)
    fpr, tpr, _ = roc_curve(y[i_te], p_te)
    ax.plot(fpr, tpr, color=accent, lw=2, label=f"AUC={test['roc_auc']:.4f}")
    ax.plot([0, 1], [0, 1], "--", color="#8A8378", lw=1)
    ax.set_xlabel("False positive rate"); ax.set_ylabel("True positive rate")
    ax.legend(loc="lower right", frameon=False); ax.set_title("Phishing checker: test ROC curve", fontsize=10)
    fig.tight_layout(); fig.savefig(OUT / "phishing_roc_curve.png", dpi=180); plt.close(fig)

    print(json.dumps({"selected": best, "test": {k: v for k, v in test.items() if k != "confusion_matrix"},
                      "test_accuracy_95ci": ci,
                      "baselines": {k: round(v["accuracy"], 4) for k, v in baselines.items()},
                      "target_90pct_met": report["target_90pct_met"]}, indent=1, default=float))


if __name__ == "__main__":
    main()
