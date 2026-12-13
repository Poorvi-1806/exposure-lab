"""Shared pieces for the deep learning models (PyTorch for training, ONNX for serving).

* The data loaders rebuild exactly the same train / validation / test splits as the classical
  scripts (same cleaning, same seed), so classical and deep models are compared on identical data.
* Every network ends in an attention-pooling layer, so the app can show which words or letters
  the model paid most attention to.
* Trained models are exported to ONNX and served with onnxruntime (small, no PyTorch needed online).
"""
from __future__ import annotations

import csv
import json
import random
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, precision_score,
                             recall_score, roc_auc_score)
from sklearn.model_selection import GroupShuffleSplit, train_test_split

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.features import feature_matrix, storage_label  # noqa: E402
from app.phishing import host_of, registered_domain  # noqa: E402
from app.sms import template_key  # noqa: E402

DATA, ART, SEED = ROOT / "data", ROOT / "ml" / "artifacts", 42


# ----------------------------------------------------------------------------- metrics
def metrics(y, p, thr=0.5):
    yhat = (np.asarray(p) >= thr).astype(int)
    return {"accuracy": float(accuracy_score(y, yhat)), "precision": float(precision_score(y, yhat, zero_division=0)),
            "recall": float(recall_score(y, yhat, zero_division=0)), "f1": float(f1_score(y, yhat, zero_division=0)),
            "roc_auc": float(roc_auc_score(y, p)), "confusion_matrix": confusion_matrix(y, yhat).tolist(), "n": int(len(y))}


def bootstrap_ci(y, p, n=1000, seed=SEED):
    rng = np.random.default_rng(seed)
    yhat = (np.asarray(p) >= 0.5).astype(int)
    accs = [float((yhat[i] == y[i]).mean()) for i in (rng.integers(0, len(y), len(y)) for _ in range(n))]
    return [float(np.percentile(accs, 2.5)), float(np.percentile(accs, 97.5))]


# ----------------------------------------------------------------------------- data (identical splits)
def three_way(y):
    idx = np.arange(len(y))
    i_tr, i_tmp = train_test_split(idx, test_size=0.30, stratify=y, random_state=SEED)
    i_va, i_te = train_test_split(i_tmp, test_size=0.50, stratify=y[i_tmp], random_state=SEED)
    return i_tr, i_va, i_te


def sms_data():
    f = DATA / "SMSSpamCollection"
    if not f.exists():
        sys.exit("Dataset not found: put SMSSpamCollection in backend/data/ (https://archive.ics.uci.edu/dataset/228)")
    raw = pd.read_csv(f, sep="\t", header=None, names=["label", "text"], quoting=csv.QUOTE_NONE, encoding="utf-8")
    raw["spam"] = (raw.label == "spam").astype(int)
    raw["key"] = raw.text.map(template_key)
    conflicting = raw.groupby("key").spam.nunique()
    clean = raw[~raw.key.isin(conflicting[conflicting > 1].index)].drop_duplicates("key").reset_index(drop=True)
    X, y = clean.text.to_numpy(), clean.spam.to_numpy()
    return X, y, three_way(y)


def phishing_data():
    f = DATA / "PhiUSIIL_Phishing_URL_Dataset.csv"
    if not f.exists():
        sys.exit("Dataset not found: put PhiUSIIL_Phishing_URL_Dataset.csv in backend/data/ (https://archive.ics.uci.edu/dataset/967)")
    raw = pd.read_csv(f, usecols=["URL", "label"])
    raw["phishing"] = 1 - raw["label"]
    raw["host"] = raw.URL.map(host_of)
    per = raw.groupby("host")["phishing"].agg(["min", "max"])
    raw = (raw[~raw.host.isin(per.index[per["min"] != per["max"]]) & (raw.host != "")]
           .drop_duplicates("host").reset_index(drop=True))
    g = raw.host.map(registered_domain).to_numpy()
    X, y = raw.URL.to_numpy(), raw.phishing.to_numpy()
    i_tr, i_tmp = next(GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=SEED).split(X, y, g))
    a, b = next(GroupShuffleSplit(n_splits=1, test_size=0.50, random_state=SEED).split(X[i_tmp], y[i_tmp], g[i_tmp]))
    return X, raw.host.to_numpy(), y, (i_tr, i_tmp[a], i_tmp[b])


def breach_data():
    data = json.loads((DATA / "hibp_breaches.json").read_text(encoding="utf-8"))
    pw = [b for b in data if "Passwords" in (b.get("DataClasses") or []) and not b.get("IsFabricated")]
    known = [(b, storage_label(b.get("Description", ""))) for b in pw]
    known = [(b, lab) for b, lab in known if lab is not None]
    X = feature_matrix([b for b, _ in known]).astype(np.float32)
    y = np.array([lab for _, lab in known])
    return X, y, three_way(y)


# ----------------------------------------------------------------------------- tokenisers
# Shared with the app (app/dl.py), so training and serving tokenise identically.
from app.dl import PAD, UNK, char_vocab, encode, encode_host, word_tokens  # noqa: E402

__all__ = ["PAD", "UNK", "char_vocab", "encode", "encode_host", "word_tokens"]


def build_vocab(token_lists, min_freq=2, max_size=8000):
    c = Counter(t for toks in token_lists for t in toks)
    words = [w for w, n in c.most_common(max_size) if n >= min_freq]
    return {w: i + 2 for i, w in enumerate(words)}


# ----------------------------------------------------------------------------- torch helpers
def torch_setup():
    import torch
    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)
    torch.set_num_threads(max(1, min(4, torch.get_num_threads())))
    try:
        torch.backends.mha.set_fastpath_enabled(False)   # plain attention path: exportable to ONNX
    except AttributeError:
        pass
    return torch


def train_net(model, Xtr, ytr, Xva=None, yva=None, epochs=12, lr=2e-3, batch=64, patience=3, weight_decay=1e-4, log=print,
              balanced=True):
    """Mini-batch AdamW. With validation data: early stopping on validation accuracy (ties broken by
    validation loss), best weights restored, and the best epoch returned. Without validation data:
    trains for exactly `epochs` epochs (used for the final refit on train + validation)."""
    import torch
    from torch import nn
    pos = float(ytr.mean())
    loss_fn = (nn.BCEWithLogitsLoss(pos_weight=torch.tensor((1 - pos) / max(pos, 1e-6))) if balanced
               else nn.BCEWithLogitsLoss())
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    Xtr_t, ytr_t = torch.as_tensor(Xtr), torch.as_tensor(ytr, dtype=torch.float32)
    has_val = Xva is not None
    if has_val:
        Xva_t, yva_t = torch.as_tensor(Xva), torch.as_tensor(yva, dtype=torch.float32)
    best, best_state, best_epoch, bad, history = None, None, epochs, 0, []
    g = torch.Generator().manual_seed(SEED)
    for ep in range(1, epochs + 1):
        t = time.time()
        model.train()
        perm = torch.randperm(len(Xtr_t), generator=g)
        total = 0.0
        for i in range(0, len(perm), batch):
            j = perm[i:i + batch]
            opt.zero_grad()
            logit, _ = model(Xtr_t[j])
            loss = loss_fn(logit, ytr_t[j])
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            total += float(loss.detach()) * len(j)
        row = {"epoch": ep, "train_loss": round(total / len(perm), 4), "seconds": round(time.time() - t, 1)}
        if has_val:
            model.eval()
            with torch.no_grad():
                va_logit = torch.cat([model(Xva_t[i:i + 2048])[0] for i in range(0, len(Xva_t), 2048)])
                va_loss = float(loss_fn(va_logit, yva_t))
                va_acc = float(((va_logit > 0).float() == yva_t).float().mean())
            row.update(val_loss=round(va_loss, 4), val_accuracy=round(va_acc, 4))
            key = (round(va_acc, 6), -va_loss)
            if best is None or key > best:
                best, bad, best_epoch = key, 0, ep
                best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
            else:
                bad += 1
        history.append(row)
        log("    epoch {epoch:2d}  train loss {train_loss:.4f}".format(**row) +
            (f"  val loss {row['val_loss']:.4f}  val acc {row['val_accuracy']:.4f}" if has_val else "") + f"  ({row['seconds']}s)")
        if has_val and bad >= patience:
            break
    if has_val:
        model.load_state_dict(best_state)
    model.eval()
    return history, best_epoch


def predict(model, X, batch=2048):
    import torch
    model.eval()
    with torch.no_grad():
        Xt = torch.as_tensor(X)
        return torch.cat([torch.sigmoid(model(Xt[i:i + batch])[0]) for i in range(0, len(Xt), batch)]).numpy()


def export_onnx(model, example, path: Path):
    """Export to ONNX (outputs: probability, attention weights) and check onnxruntime agrees with PyTorch."""
    import onnxruntime as ort
    import torch

    class Wrapped(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, x):
            logit, att = self.m(x)
            return torch.sigmoid(logit), att

    w = Wrapped(model).eval()
    kwargs = dict(input_names=["x"], output_names=["prob", "attention"],
                  dynamic_axes={"x": {0: "batch"}, "prob": {0: "batch"}, "attention": {0: "batch"}}, opset_version=17)
    try:
        torch.onnx.export(w, (example,), str(path), dynamo=False, **kwargs)
    except TypeError:
        torch.onnx.export(w, (example,), str(path), **kwargs)
    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    with torch.no_grad():
        ref = w(example)[0].numpy()
    got = sess.run(["prob"], {"x": example.numpy()})[0]
    diff = float(np.abs(ref - got).max())
    assert diff < 1e-4, f"ONNX output differs from PyTorch by {diff}"
    return {"file": path.name, "size_kb": round(path.stat().st_size / 1024, 1), "max_diff_vs_pytorch": diff}


def onnx_predict(path: Path, X, batch=4096):
    import onnxruntime as ort
    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    return np.concatenate([sess.run(["prob"], {"x": X[i:i + batch]})[0] for i in range(0, len(X), batch)])


def count_params(model):
    return int(sum(p.numel() for p in model.parameters()))
