"""Deep learning for the scam message checker: Transformer encoder and BiLSTM-with-attention.

Run from backend/ (venv active, PyTorch installed):   python -m ml.train_sms_dl

* Same cleaned data and the same 70/15/15 split (seed 42) as ml/train_sms.py, so the deep and
  classical models are compared on identical messages. The vocabulary is built from training data only.
* Candidates: Transformer encoder, BiLSTM + attention, the classical TF-IDF model, and hybrids that
  average a deep model with the classical one. The winner is picked on VALIDATION accuracy only;
  every candidate's test score is reported once, for transparency.
* Deep models are exported to ONNX (served with onnxruntime) and checked against PyTorch.
"""
from __future__ import annotations

import json
import time

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from ml.dl_common import (ART, SEED, bootstrap_ci, build_vocab, count_params, encode, export_onnx, metrics,
                          predict, sms_data, torch_setup, train_net, word_tokens)

MAX_LEN = 60
SEEDS = (42, 7, 123, 2024, 99)


def main():
    torch = torch_setup()
    from ml.dl_models import SeedEnsemble, SmsBiLSTM, SmsTransformer

    t0 = time.time()
    X, y, (i_tr, i_va, i_te) = sms_data()
    print(f"messages {len(y)}  split {len(i_tr)}/{len(i_va)}/{len(i_te)}")
    toks = [word_tokens(t) for t in X]
    vocab = build_vocab([toks[i] for i in i_tr], min_freq=2)
    ids = np.array([encode(t, vocab, MAX_LEN) for t in toks], dtype=np.int64)
    lengths = np.array([len(t) for t in toks])
    print(f"vocabulary {len(vocab) + 2} tokens (training data only); messages longer than {MAX_LEN} tokens: "
          f"{(lengths > MAX_LEN).mean() * 100:.1f}%")

    nets = {
        "transformer_encoder": lambda: SmsTransformer(len(vocab) + 2, MAX_LEN),
        "bilstm_attention": lambda: SmsBiLSTM(len(vocab) + 2),
    }
    from sklearn.base import clone
    saved = joblib.load(ART / "sms_model.joblib")

    # ---- stage 1: model selection (everything trained on TRAIN only, compared on VALIDATION)
    val_p, info = {}, {}
    for name, make in nets.items():
        print(f"\n  [selection] training {name} on the training set ({len(SEEDS)} random starts)")
        t, members, eps, hists = time.time(), [], [], []
        for sd in SEEDS:
            torch.manual_seed(sd)
            m = make()
            hist, best_ep = train_net(m, ids[i_tr], y[i_tr], ids[i_va], y[i_va], epochs=20, lr=2e-3, batch=64,
                                      patience=5, log=lambda *_: None)
            members.append(m); eps.append(best_ep); hists.append(hist)
            print(f"    seed {sd}: best epoch {best_ep}, val acc {max(h['val_accuracy'] for h in hist):.4f}")
        singles = [predict(m, ids[i_va]) for m in members]
        val_p[name] = np.mean(singles, axis=0)
        single_acc = [metrics(y[i_va], p)["accuracy"] for p in singles]
        info[name] = {"parameters_per_member": count_params(members[0]), "members": len(SEEDS),
                      "best_epochs": eps, "final_epochs": int(round(float(np.median(eps)))),
                      "single_run_val_accuracy_mean": float(np.mean(single_acc)),
                      "single_run_val_accuracy_std": float(np.std(single_acc)),
                      "selection_seconds": round(time.time() - t, 1), "history": hists[0]}
    classical_tr = clone(saved["model"]).fit(X[i_tr], y[i_tr])
    val_p["classical_tfidf_logreg"] = classical_tr.predict_proba(X[i_va])[:, 1]
    for name in nets:
        val_p[f"hybrid_{name}+classical"] = (val_p[name] + val_p["classical_tfidf_logreg"]) / 2
    val = {k: metrics(y[i_va], p) for k, p in val_p.items()}
    chosen = max(val, key=lambda k: (round(val[k]["accuracy"], 6), val[k]["roc_auc"]))
    deep_best = max(nets, key=lambda k: (round(val[k]["accuracy"], 6), val[k]["roc_auc"]))
    print("\n  validation accuracy:", {k: round(v["accuracy"], 4) for k, v in val.items()})
    print(f"  chosen on validation: {chosen}")

    # ---- stage 2: refit on TRAIN + VALIDATION (same protocol as the classical model), score TEST once
    i_tv = np.concatenate([i_tr, i_va])
    trained, test_p = {}, {}
    for name, make in nets.items():
        ep = info[name]["final_epochs"]
        print(f"\n  [final] refitting {name} on train + validation: {len(SEEDS)} starts x {ep} epochs")
        t, members = time.time(), []
        for sd in SEEDS:
            torch.manual_seed(sd)
            m = make()
            train_net(m, ids[i_tv], y[i_tv], epochs=ep, lr=2e-3, batch=64, log=lambda *_: None)
            members.append(m)
        m = SeedEnsemble(members).eval()
        info[name]["final_fit_seconds"] = round(time.time() - t, 1)
        trained[name] = m
        test_p[name] = predict(m, ids[i_te])
    test_p["classical_tfidf_logreg"] = saved["model"].predict_proba(X[i_te])[:, 1]
    for name in nets:
        test_p[f"hybrid_{name}+classical"] = (test_p[name] + test_p["classical_tfidf_logreg"]) / 2
    test = {k: metrics(y[i_te], p) for k, p in test_p.items()}

    onnx = {}
    example = torch.as_tensor(ids[i_te[:4]])
    for name, m in trained.items():
        onnx[name] = export_onnx(m, example, ART / f"sms_{name}.onnx")
    print("  ONNX:", onnx)

    tm = test[chosen]
    tm["accuracy_95ci"] = bootstrap_ci(y[i_te], test_p[chosen])
    report = {
        "task": "Scam message checker – deep learning",
        "dataset": "SMS Spam Collection v.1 (UCI 228), duplicates/templates removed as in train_sms.py",
        "split": {"train": int(len(i_tr)), "validation": int(len(i_va)), "test": int(len(i_te)), "seed": SEED},
        "tokeniser": {"type": "word-level after clean_text()", "vocabulary": len(vocab) + 2, "max_len": MAX_LEN},
        "architectures": {
            "ensembling": f"each network is trained from {len(SEEDS)} random starts and their probabilities averaged (deep ensemble)",
            "transformer_encoder": "embedding 64 + learned positions → 2 Transformer encoder blocks (4-head self-attention, "
                                   "feed-forward 128, GELU, LayerNorm, dropout 0.15) → attention pooling → linear",
            "bilstm_attention": "embedding 64 → bidirectional LSTM (64 per direction) → attention pooling → dropout → linear",
        },
        "training": {"optimizer": "AdamW lr 2e-3, weight decay 1e-4", "loss": "binary cross-entropy, class-balanced",
                     "batch": 64, "max_epochs": 20, "early_stopping": "validation accuracy (ties: validation loss), patience 5",
                     "protocol": "select on validation with train-only fits, then refit on train+validation for the best epoch count and score test once (same as the classical model)",
                     "seed": SEED},
        "models": info,
        "validation": val,
        "test_all_candidates": test,
        "selected_model": chosen,
        "attention_model": deep_best,
        "test_metrics": tm,
        "onnx": onnx,
        "minutes": round((time.time() - t0) / 60, 1),
    }
    (ART / "sms_dl_metrics.json").write_text(json.dumps(report, indent=2))
    json.dump({"vocab": vocab, "max_len": MAX_LEN, "selected": chosen, "attention_model": deep_best,
               "files": {k: v["file"] for k, v in onnx.items()},
               "test_accuracy": tm["accuracy"]}, open(ART / "sms_dl.json", "w"))

    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    for name in nets:
        hist = info[name]["history"]  # selection run (has validation curves)
        axes[0].plot([h["epoch"] for h in hist], [h["val_loss"] for h in hist], marker="o", label=name)
        axes[1].plot([h["epoch"] for h in hist], [h["val_accuracy"] for h in hist], marker="o", label=name)
    axes[0].set_title("Validation loss"); axes[1].set_title("Validation accuracy")
    for a in axes:
        a.set_xlabel("epoch"); a.legend(); a.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(ART / "sms_dl_training_curves.png", dpi=150); plt.close(fig)

    print(f"\n  TEST ({chosen}): accuracy {tm['accuracy'] * 100:.2f}%  CI {tm['accuracy_95ci'][0] * 100:.1f}-"
          f"{tm['accuracy_95ci'][1] * 100:.1f}%  precision {tm['precision']:.3f}  recall {tm['recall']:.3f}  AUC {tm['roc_auc']:.4f}")
    for k in test:
        print(f"    {k:42s} val {val[k]['accuracy'] * 100:6.2f}%   test {test[k]['accuracy'] * 100:6.2f}%")
    print(f"  done in {report['minutes']} min")


if __name__ == "__main__":
    main()
