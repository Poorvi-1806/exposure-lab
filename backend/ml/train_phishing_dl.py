"""Deep learning for the phishing link checker: a character-level CNN over the website name.

Run from backend/ (venv active, PyTorch installed):   python -m ml.train_phishing_dl

* Same cleaned PhiUSIIL hosts and the same domain-grouped split (seed 42) as ml/train_phishing.py.
  The network sees ONLY the website name (no https://, no www., no path), so the dataset's
  "https://www." shortcut is impossible to learn.
* Candidates: char-CNN, the classical char TF-IDF model, and their hybrid.
  Chosen on validation; refit on train + validation; test scored once.
"""
from __future__ import annotations

import json
import time

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from ml.dl_common import (ART, bootstrap_ci, char_vocab, count_params, encode_host, export_onnx, metrics,
                          phishing_data, predict, torch_setup, train_net)

MAX_LEN = 64
SEEDS = (42,)
EPOCHS, PATIENCE, BATCH, LR = 10, 2, 256, 2e-3


def main():
    torch = torch_setup()
    from sklearn.base import clone

    from ml.dl_models import CharCNN, SeedEnsemble

    t0 = time.time()
    urls, hosts, y, (i_tr, i_va, i_te) = phishing_data()
    print(f"hosts {len(y)}  split {len(i_tr)}/{len(i_va)}/{len(i_te)}")
    vocab = char_vocab()
    ids = np.array([encode_host(h, vocab, MAX_LEN) for h in hosts], dtype=np.int64)
    lens = np.array([len(h) for h in hosts])
    print(f"characters {len(vocab) + 2}; names longer than {MAX_LEN} (start trimmed): {(lens > MAX_LEN).mean() * 100:.2f}%")
    make = lambda: CharCNN(len(vocab) + 2)  # noqa: E731

    saved = joblib.load(ART / "phishing_model.joblib")
    info = {}

    # ---- stage 1: selection on validation (train-only fits)
    print(f"\n  [selection] char-CNN on the training set ({len(SEEDS)} random starts)")
    t, members, eps, hists = time.time(), [], [], []
    for sd in SEEDS:
        torch.manual_seed(sd)
        m = make()
        hist, ep = train_net(m, ids[i_tr], y[i_tr], ids[i_va], y[i_va], epochs=EPOCHS, lr=LR, batch=BATCH,
                             patience=PATIENCE)
        members.append(m); eps.append(ep); hists.append(hist)
        print(f"    seed {sd}: best epoch {ep}")
    singles = [predict(m, ids[i_va]) for m in members]
    val_p = {"char_cnn": np.mean(singles, axis=0)}
    sacc = [metrics(y[i_va], p)["accuracy"] for p in singles]
    info["char_cnn"] = {"parameters_per_member": count_params(members[0]), "members": len(SEEDS), "best_epochs": eps,
                        "final_epochs": int(round(float(np.median(eps)))),
                        "single_run_val_accuracy_mean": float(np.mean(sacc)), "single_run_val_accuracy_std": float(np.std(sacc)),
                        "selection_seconds": round(time.time() - t, 1), "history": hists[0]}
    print("  fitting the classical model on the training set for a fair comparison ...")
    classical_tr = clone(saved["model"]).fit(urls[i_tr], y[i_tr])
    val_p["classical_char_tfidf_logreg"] = classical_tr.predict_proba(urls[i_va])[:, 1]
    val_p["hybrid_char_cnn+classical"] = (val_p["char_cnn"] + val_p["classical_char_tfidf_logreg"]) / 2
    val = {k: metrics(y[i_va], p) for k, p in val_p.items()}
    chosen = max(val, key=lambda k: (round(val[k]["accuracy"], 6), val[k]["roc_auc"]))
    print("  validation accuracy:", {k: round(v["accuracy"], 4) for k, v in val.items()}, "→ chosen:", chosen)

    # ---- stage 2: refit on train + validation, score test once
    i_tv = np.concatenate([i_tr, i_va])
    ep = info["char_cnn"]["final_epochs"]
    print(f"\n  [final] char-CNN on train + validation: {len(SEEDS)} starts x {ep} epochs")
    t, members = time.time(), []
    for sd in SEEDS:
        torch.manual_seed(sd)
        m = make()
        train_net(m, ids[i_tv], y[i_tv], epochs=ep, lr=LR, batch=BATCH)
        members.append(m)
    net = SeedEnsemble(members).eval()
    info["char_cnn"]["final_fit_seconds"] = round(time.time() - t, 1)
    test_p = {"char_cnn": predict(net, ids[i_te]),
              "classical_char_tfidf_logreg": saved["model"].predict_proba(urls[i_te])[:, 1]}
    test_p["hybrid_char_cnn+classical"] = (test_p["char_cnn"] + test_p["classical_char_tfidf_logreg"]) / 2
    test = {k: metrics(y[i_te], p) for k, p in test_p.items()}

    onnx = export_onnx(net, torch.as_tensor(ids[i_te[:4]]), ART / "phishing_char_cnn.onnx")
    tm = test[chosen]
    tm["accuracy_95ci"] = bootstrap_ci(y[i_te], test_p[chosen])
    report = {
        "task": "Phishing link checker – deep learning",
        "dataset": "PhiUSIIL (UCI 967), hosts de-duplicated as in train_phishing.py; website name only",
        "split": {"train": int(len(i_tr)), "validation": int(len(i_va)), "test": int(len(i_te)),
                  "method": "GroupShuffleSplit by registered domain, seed 42"},
        "input": {"type": "characters of the website name (a-z, 0-9, '.', '-', '_')", "max_len": MAX_LEN},
        "architecture": "character embedding 32 → four parallel 1-D convolutions (widths 2, 3, 4, 5; 96 filters each, ReLU) "
                        "→ attention pooling + max pooling → dense 64 → output; deep ensemble of "
                        f"{len(SEEDS)} random starts",
        "training": {"optimizer": f"AdamW lr {LR}, weight decay 1e-4", "loss": "binary cross-entropy, class-balanced",
                     "batch": BATCH, "max_epochs": EPOCHS, "early_stopping": f"validation accuracy, patience {PATIENCE}",
                     "protocol": "select on validation with train-only fits, refit on train+validation, test once"},
        "models": info, "validation": val, "test_all_candidates": test,
        "selected_model": chosen, "test_metrics": tm, "onnx": onnx,
        "minutes": round((time.time() - t0) / 60, 1),
    }
    (ART / "phishing_dl_metrics.json").write_text(json.dumps(report, indent=2))
    json.dump({"max_len": MAX_LEN, "selected": chosen, "file": onnx["file"], "test_accuracy": tm["accuracy"]},
              open(ART / "phishing_dl.json", "w"))

    hist = info["char_cnn"]["history"]
    fig, ax = plt.subplots(figsize=(5.5, 3.6))
    ax.plot([h["epoch"] for h in hist], [h["val_accuracy"] for h in hist], marker="o", label="validation accuracy")
    ax.plot([h["epoch"] for h in hist], [h["train_loss"] for h in hist], marker="s", label="training loss")
    ax.set_xlabel("epoch"); ax.set_title("Char-CNN training (seed 42)"); ax.legend(); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(ART / "phishing_dl_training_curves.png", dpi=150); plt.close(fig)

    print(f"\n  TEST ({chosen}): accuracy {tm['accuracy'] * 100:.2f}%  CI {tm['accuracy_95ci'][0] * 100:.1f}-"
          f"{tm['accuracy_95ci'][1] * 100:.1f}%  precision {tm['precision']:.3f}  recall {tm['recall']:.3f}  AUC {tm['roc_auc']:.4f}")
    for k in test:
        print(f"    {k:32s} val {val[k]['accuracy'] * 100:6.2f}%   test {test[k]['accuracy'] * 100:6.2f}%")
    print(f"  done in {report['minutes']} min")


if __name__ == "__main__":
    main()
