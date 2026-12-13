"""Deep learning for the breach password-storage model: a feed-forward neural network (MLP).

Run from backend/ (venv active, PyTorch installed):   python -m ml.train_breach_dl

Same 58 features and the same 70/15/15 split (seed 42) as ml/train.py. Only 510 labelled breaches
exist, so this is an honest test of whether a neural network helps on small tabular data.
The MLP is compared with the saved tree model on VALIDATION (both trained on train only);
it replaces the tree model in the app only if it wins there (on ROC-AUC, the same rule ml/train.py uses).
"""
from __future__ import annotations

import json
import time

import joblib
import numpy as np

from ml.dl_common import ART, bootstrap_ci, breach_data, count_params, export_onnx, metrics, predict, torch_setup, train_net

SEEDS = (42, 7, 123, 2024, 99)


def main():
    torch = torch_setup()
    from sklearn.base import clone

    from ml.dl_models import BreachMLP, SeedEnsemble

    t0 = time.time()
    X, y, (i_tr, i_va, i_te) = breach_data()
    print(f"breaches {len(y)} (weak {int(y.sum())}, strong {int(len(y) - y.sum())})  split {len(i_tr)}/{len(i_va)}/{len(i_te)}")

    def make(idx):
        mu, sd = X[idx].mean(0), X[idx].std(0) + 1e-6
        return BreachMLP(X.shape[1], mu, sd)

    saved = joblib.load(ART / "model.joblib")
    print("\n  [selection] MLP on the training set")
    members, eps = [], []
    for sd in SEEDS:
        torch.manual_seed(sd)
        m = make(i_tr)
        _, ep = train_net(m, X[i_tr], y[i_tr], X[i_va], y[i_va], epochs=200, lr=1e-3, batch=32, patience=25,
                          weight_decay=1e-3, log=lambda *_: None, balanced=False)
        members.append(m); eps.append(ep)
    val_p = {"mlp": np.mean([predict(m, X[i_va]) for m in members], axis=0)}
    tree = clone(saved["model"]).fit(X[i_tr], y[i_tr])
    tree_name = f"classical_{saved.get('model_name', 'tree_model')}"
    val_p[tree_name] = tree.predict_proba(X[i_va])[:, 1]
    val_p["hybrid_mlp+classical"] = (val_p["mlp"] + val_p[tree_name]) / 2
    val = {k: metrics(y[i_va], p) for k, p in val_p.items()}
    # Same rule as ml/train.py: pick on validation ROC-AUC. With 76 validation breaches, accuracy alone
    # would reward a network that just predicts "weak" for everything (the majority class).
    chosen = max(val, key=lambda k: (round(val[k]["roc_auc"], 6), val[k]["accuracy"]))
    print("  validation accuracy:", {k: round(v["accuracy"], 4) for k, v in val.items()}, "→ chosen:", chosen)

    i_tv = np.concatenate([i_tr, i_va])
    final_ep = int(round(float(np.median(eps))))
    members = []
    for sd in SEEDS:
        torch.manual_seed(sd)
        m = make(i_tv)
        train_net(m, X[i_tv], y[i_tv], epochs=final_ep, lr=1e-3, batch=32, weight_decay=1e-3, log=lambda *_: None,
                  balanced=False)
        members.append(m)
    net = SeedEnsemble(members).eval()
    test_p = {"mlp": predict(net, X[i_te]), tree_name: saved["model"].predict_proba(X[i_te])[:, 1]}
    test_p["hybrid_mlp+classical"] = (test_p["mlp"] + test_p[tree_name]) / 2
    test = {k: metrics(y[i_te], p) for k, p in test_p.items()}
    onnx = export_onnx(net, torch.as_tensor(X[i_te[:4]]), ART / "breach_mlp.onnx")
    tm = test[chosen]
    tm["accuracy_95ci"] = bootstrap_ci(y[i_te], test_p[chosen])
    report = {
        "task": "Breach password-storage model – deep learning",
        "split": {"train": int(len(i_tr)), "validation": int(len(i_va)), "test": int(len(i_te)), "seed": 42},
        "architecture": f"standardised 58 features → dense 64 (ReLU, dropout 0.3) → dense 32 (ReLU, dropout 0.3) → output; "
                        f"deep ensemble of {len(SEEDS)} random starts",
        "training": {"optimizer": "AdamW lr 1e-3, weight decay 1e-3", "loss": "binary cross-entropy (unweighted, like the tree model)", "batch": 32, "max_epochs": 200,
                     "early_stopping": "validation accuracy, patience 25", "best_epochs": eps, "final_epochs": final_ep},
        "parameters_per_member": count_params(members[0]),
        "validation": val, "test_all_candidates": test, "selected_model": chosen, "test_metrics": tm, "onnx": onnx,
        "selection_rule": "validation ROC-AUC (as in ml/train.py)",
        "note": "With only 510 labelled breaches, tree models usually match or beat neural networks on tabular data.",
        "minutes": round((time.time() - t0) / 60, 1),
    }
    (ART / "breach_dl_metrics.json").write_text(json.dumps(report, indent=2))
    json.dump({"selected": chosen, "file": onnx["file"], "test_accuracy": tm["accuracy"]}, open(ART / "breach_dl.json", "w"))
    print(f"\n  TEST ({chosen}): accuracy {tm['accuracy'] * 100:.2f}%")
    for k in test:
        print(f"    {k:40s} val {val[k]['accuracy'] * 100:6.2f}%   test {test[k]['accuracy'] * 100:6.2f}%")


if __name__ == "__main__":
    main()
