"""Train the breach password-storage classifier on the real HIBP breach catalogue.

Task      : given only a breach's structured metadata, predict whether its
            passwords were stored WEAKLY (plain text / MD5 / SHA-1 / unsalted)
            or STRONGLY (bcrypt / Argon2 / scrypt / PBKDF2 / sha512crypt).
Label     : derived from HIBP's human-written Description (see features.storage_label).
Features  : structured fields only (never the Description) -> no target leakage.
Dataset   : https://haveibeenpwned.com/api/v3/breaches  (CC BY 4.0, attribution required)

Run:  python -m ml.train        (from backend/)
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
from lightgbm import LGBMClassifier
from scipy.stats import loguniform, randint, uniform
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score,
                             precision_score, recall_score, roc_auc_score,
                             roc_curve)
from sklearn.model_selection import (RandomizedSearchCV, StratifiedKFold,
                                     cross_val_score, train_test_split)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBClassifier

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.features import FEATURE_NAMES, feature_matrix, storage_label  # noqa: E402

DATA = ROOT / "data" / "hibp_breaches.json"
OUT = ROOT / "ml" / "artifacts"
SEED = 42


def metrics(y, p, thr=0.5):
    yhat = (p >= thr).astype(int)
    return {
        "accuracy": accuracy_score(y, yhat),
        "precision": precision_score(y, yhat, zero_division=0),
        "recall": recall_score(y, yhat, zero_division=0),
        "f1": f1_score(y, yhat, zero_division=0),
        "roc_auc": roc_auc_score(y, p),
        "confusion_matrix": confusion_matrix(y, yhat).tolist(),
        "n": int(len(y)),
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    raw = json.loads(DATA.read_text(encoding="utf-8"))

    # ---- preprocessing ---------------------------------------------------
    pw = [b for b in raw if "Passwords" in (b.get("DataClasses") or [])]
    pw = [b for b in pw if not b.get("IsFabricated")]          # drop known-fake data
    labelled = [(b, storage_label(b.get("Description", ""))) for b in pw]
    known = [(b, y) for b, y in labelled if y is not None]
    names = [b["Name"] for b, _ in known]
    assert len(names) == len(set(names)), "duplicate breach names"
    X = feature_matrix([b for b, _ in known])
    y = np.array([lab for _, lab in known])
    prep = {
        "catalogue_breaches": len(raw),
        "with_passwords_non_fabricated": len(pw),
        "labelled": len(known),
        "unlabelled_excluded": len(pw) - len(known),
        "weak": int(y.sum()), "strong": int((1 - y).sum()),
        "n_features": X.shape[1],
    }
    print("preprocessing:", prep)

    # ---- split 70 / 15 / 15, stratified ---------------------------------
    idx = np.arange(len(y))
    i_tr, i_tmp = train_test_split(idx, test_size=0.30, stratify=y, random_state=SEED)
    i_va, i_te = train_test_split(i_tmp, test_size=0.50, stratify=y[i_tmp], random_state=SEED)
    Xtr, ytr, Xva, yva, Xte, yte = X[i_tr], y[i_tr], X[i_va], y[i_va], X[i_te], y[i_te]

    # leakage audit: no breach in two splits; count identical feature rows across splits
    s_tr, s_va, s_te = ({names[i] for i in s} for s in (i_tr, i_va, i_te))
    rows = lambda ii: {tuple(X[i]) for i in ii}
    leak = {
        "name_overlap_train_test": len(s_tr & s_te), "name_overlap_train_val": len(s_tr & s_va),
        "identical_feature_rows_train_test": len(rows(i_tr) & rows(i_te)),
        "description_used_as_feature": any("desc" in f for f in FEATURE_NAMES),
    }
    print("leakage audit:", leak)

    cv = StratifiedKFold(5, shuffle=True, random_state=SEED)
    spw = (ytr == 0).sum() / max((ytr == 1).sum(), 1)
    candidates = {
        "logistic_regression": (
            make_pipeline(StandardScaler(), LogisticRegression(max_iter=4000, random_state=SEED)),
            {"logisticregression__C": loguniform(1e-3, 1e2)}),
        "random_forest": (
            RandomForestClassifier(random_state=SEED, n_jobs=-1),
            {"n_estimators": randint(200, 700), "max_depth": [None, 4, 6, 8, 12, 16],
             "min_samples_leaf": randint(1, 8), "max_features": ["sqrt", 0.3, 0.5]}),
        "xgboost": (
            XGBClassifier(random_state=SEED, eval_metric="logloss", n_jobs=2, scale_pos_weight=spw),
            {"n_estimators": randint(100, 600), "max_depth": randint(2, 7),
             "learning_rate": loguniform(0.01, 0.3), "subsample": uniform(0.6, 0.4),
             "colsample_bytree": uniform(0.5, 0.5), "min_child_weight": randint(1, 8)}),
        "lightgbm": (
            LGBMClassifier(random_state=SEED, verbose=-1, n_jobs=2),
            {"n_estimators": randint(100, 600), "num_leaves": randint(4, 32),
             "learning_rate": loguniform(0.01, 0.3), "subsample": uniform(0.6, 0.4),
             "subsample_freq": [1], "colsample_bytree": uniform(0.5, 0.5),
             "min_child_samples": randint(5, 40)}),
    }

    results, fitted = {}, {}
    for name, (est, grid) in candidates.items():
        t = time.time()
        search = RandomizedSearchCV(est, grid, n_iter=40, scoring="roc_auc", cv=cv,
                                    random_state=SEED, n_jobs=1)
        search.fit(Xtr, ytr)
        p_va = search.best_estimator_.predict_proba(Xva)[:, 1]
        results[name] = {"cv_roc_auc_train": search.best_score_,
                         "best_params": {k: (v.item() if hasattr(v, "item") else v)
                                         for k, v in search.best_params_.items()},
                         "validation": metrics(yva, p_va), "seconds": round(time.time() - t, 1)}
        fitted[name] = search.best_estimator_
        print(f"{name:20s} cv_auc={search.best_score_:.3f} val_auc={results[name]['validation']['roc_auc']:.3f} "
              f"val_acc={results[name]['validation']['accuracy']:.3f}")

    best = max(results, key=lambda k: results[k]["validation"]["roc_auc"])
    print("selected on validation ROC-AUC:", best)

    # refit best config on train+val, evaluate ONCE on the untouched test set
    from sklearn.base import clone
    final = clone(fitted[best]).fit(np.vstack([Xtr, Xva]), np.concatenate([ytr, yva]))
    p_te = final.predict_proba(Xte)[:, 1]
    test = metrics(yte, p_te)

    # robustness: 5-fold CV of the final config on train+val
    cv_scores = cross_val_score(clone(fitted[best]), np.vstack([Xtr, Xva]),
                                np.concatenate([ytr, yva]), cv=cv, scoring="accuracy")

    # headline stability estimate: 5x5 repeated stratified CV on train+val,
    # selected model vs the breach-year-only baseline (test set untouched)
    from sklearn.model_selection import RepeatedStratifiedKFold, cross_validate
    rcv = RepeatedStratifiedKFold(n_splits=5, n_repeats=5, random_state=SEED)
    Xtv, ytv = np.vstack([Xtr, Xva]), np.concatenate([ytr, yva])
    yr_idx = FEATURE_NAMES.index("breach_year")
    rep_model = cross_validate(clone(fitted[best]), Xtv, ytv, cv=rcv,
                               scoring=["accuracy", "roc_auc", "f1"])
    rep_year = cross_validate(LogisticRegression(), Xtv[:, [yr_idx]], ytv, cv=rcv,
                              scoring=["accuracy", "roc_auc", "f1"])
    repeated_cv = {
        who: {m: {"mean": float(r[f"test_{m}"].mean()), "std": float(r[f"test_{m}"].std())}
              for m in ("accuracy", "roc_auc", "f1")}
        for who, r in (("selected_model", rep_model), ("breach_year_only", rep_year))
    }
    print("repeated 5x5 CV:", json.dumps(repeated_cv))

    # baselines on the same test set
    dummy = DummyClassifier(strategy="most_frequent").fit(Xtr, ytr)
    yr = FEATURE_NAMES.index("breach_year")
    year_lr = LogisticRegression().fit(Xtr[:, [yr]], ytr)
    baselines = {
        "majority_class": metrics(yte, dummy.predict_proba(Xte)[:, 1]),
        "breach_year_only_logreg": metrics(yte, year_lr.predict_proba(Xte[:, [yr]])[:, 1]),
    }

    # interpretability: permutation importance on validation (test stays clean)
    pi = permutation_importance(fitted[best], Xva, yva, scoring="roc_auc",
                                n_repeats=20, random_state=SEED)
    order = np.argsort(pi.importances_mean)[::-1][:12]
    importance = [{"feature": FEATURE_NAMES[i], "importance": float(pi.importances_mean[i])}
                  for i in order]

    report = {
        "task": "Predict weak (crackable) vs strong password storage from breach metadata",
        "dataset": {"name": "Have I Been Pwned breach catalogue (API v3 /breaches)",
                    "url": "https://haveibeenpwned.com/api/v3/breaches",
                    "license": "CC BY 4.0 - attribution to haveibeenpwned.com required",
                    "snapshot_latest_added": max(b["AddedDate"] for b in raw)},
        "preprocessing": prep,
        "split": {"train": len(i_tr), "validation": len(i_va), "test": len(i_te), "seed": SEED},
        "leakage_audit": leak,
        "model_selection": results,
        "selected_model": best,
        "test_metrics": test,
        "cv_accuracy_trainval_mean": float(cv_scores.mean()),
        "cv_accuracy_trainval_std": float(cv_scores.std()),
        "baselines_test": baselines,
        "repeated_cv_5x5_trainval": repeated_cv,
        "permutation_importance_val": importance,
        "target_90pct_met": test["accuracy"] >= 0.90,
    }
    (OUT / "metrics.json").write_text(json.dumps(report, indent=2, default=float))
    joblib.dump({"model": final, "feature_names": FEATURE_NAMES, "model_name": best,
                 "test_metrics": test}, OUT / "model.joblib")

    # ---- plots -----------------------------------------------------------
    ink, accent, paper = "#1E1B16", "#B5432A", "#F5F1E8"
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": ink,
                         "axes.labelcolor": ink, "xtick.color": ink, "ytick.color": ink})
    cm = np.array(test["confusion_matrix"])
    fig, ax = plt.subplots(figsize=(4.4, 3.8), facecolor=paper)
    ax.imshow(cm, cmap="Oranges")
    for (r, c), v in np.ndenumerate(cm):
        ax.text(c, r, str(v), ha="center", va="center", fontsize=16,
                color="white" if v > cm.max() / 2 else ink)
    ax.set_xticks([0, 1], ["Strong", "Weak"]); ax.set_yticks([0, 1], ["Strong", "Weak"])
    ax.set_xlabel("Predicted"); ax.set_ylabel("Actual")
    ax.set_title(f"Test confusion matrix ({best})", fontsize=10)
    fig.tight_layout(); fig.savefig(OUT / "confusion_matrix.png", dpi=180); plt.close(fig)

    fig, ax = plt.subplots(figsize=(4.6, 3.8), facecolor=paper)
    fpr, tpr, _ = roc_curve(yte, p_te)
    ax.plot(fpr, tpr, color=accent, lw=2, label=f"{best}  AUC={test['roc_auc']:.3f}")
    ax.plot([0, 1], [0, 1], "--", color="#8A8378", lw=1, label="chance")
    ax.set_xlabel("False positive rate"); ax.set_ylabel("True positive rate")
    ax.legend(loc="lower right", fontsize=8, frameon=False); ax.set_title("Test ROC curve", fontsize=10)
    fig.tight_layout(); fig.savefig(OUT / "roc_curve.png", dpi=180); plt.close(fig)

    fig, ax = plt.subplots(figsize=(5.6, 3.8), facecolor=paper)
    labels = [d["feature"] for d in importance][::-1]
    ax.barh(labels, [d["importance"] for d in importance][::-1], color=accent)
    ax.set_xlabel("Drop in validation ROC-AUC when shuffled")
    ax.set_title("Permutation feature importance", fontsize=10)
    fig.tight_layout(); fig.savefig(OUT / "feature_importance.png", dpi=180); plt.close(fig)

    print(json.dumps({"selected": best, "test": test, "baselines": {k: v["accuracy"] for k, v in baselines.items()},
                      "cv_acc": [float(cv_scores.mean()), float(cv_scores.std())]}, indent=1, default=float))


if __name__ == "__main__":
    main()
