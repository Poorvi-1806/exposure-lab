"""Serving the deep learning models (ONNX, via onnxruntime) and the tokenisers they were trained with.

The training scripts in ml/ import the tokenisers from here, so training and serving always
turn text into numbers in exactly the same way.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache

import numpy as np

from . import config
from .sms import clean_text

ART = config.BASE_DIR / "ml" / "artifacts"
PAD, UNK = 0, 1
FRIENDLY = {"urltoken": "link", "moneytoken": "money amount", "longnumtoken": "long number"}
STOP = {"a", "an", "the", "to", "you", "your", "is", "are", "for", "of", "and", "in", "on", "at", "it", "i", "me", "my",
        "be", "this", "that", "with", "or", "0", "u", "ur", "we", "our", "have", "has", "will", "can", "now"}


# ----------------------------------------------------------------------------- tokenisers (shared with training)
def word_tokens(text: str) -> list[str]:
    return re.findall(r"[a-z]+|0|[!?£$₹]", clean_text(text))


def encode(tokens, vocab, max_len):
    ids = [vocab.get(t, UNK) for t in tokens][:max_len] or [UNK]   # an emoji-only message still gets one token
    return ids + [PAD] * (max_len - len(ids))


def char_vocab():
    return {c: i + 2 for i, c in enumerate("abcdefghijklmnopqrstuvwxyz0123456789.-_")}


def encode_host(host: str, vocab, max_len):
    ids = [vocab.get(c, UNK) for c in host.lower()][-max_len:]   # keep the end: the registered domain
    return [PAD] * (max_len - len(ids)) + ids


# ----------------------------------------------------------------------------- loading
@lru_cache(maxsize=None)
def _session(name: str):
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    return ort.InferenceSession(str(ART / name), opts, providers=["CPUExecutionProvider"])


def _cfg(name: str):
    f = ART / name
    return json.loads(f.read_text()) if f.exists() else None


def sms_ready() -> bool:
    c = _cfg("sms_dl.json")
    return bool(c) and all((ART / f).exists() for f in c["files"].values())


def phishing_ready() -> bool:
    c = _cfg("phishing_dl.json")
    return bool(c) and (ART / c["file"]).exists()


# ----------------------------------------------------------------------------- inference
def sms_predict(text: str, classical_p: float) -> dict:
    """Returns the probability from the model chosen on validation, plus the words the deep model focused on."""
    c = _cfg("sms_dl.json")
    toks = word_tokens(text)
    x = np.array([encode(toks, c["vocab"], c["max_len"])], dtype=np.int64)
    deep = {}
    for name, f in c["files"].items():
        prob, att = _session(f).run(["prob", "attention"], {"x": x})
        deep[name] = (float(prob[0]), att[0])
    sel = c["selected"]
    if sel.startswith("hybrid_"):
        net = sel[len("hybrid_"):].split("+")[0]
        p = (deep[net][0] + classical_p) / 2
    elif sel in deep:
        p = deep[sel][0]
    else:
        p = classical_p
    att = deep[c["attention_model"]][1][:len(toks)]
    return {"p": p, "model": sel, "focus": _top_words(toks, att)}


def _top_words(toks, att, k=4):
    if not len(toks):
        return []
    scores = {}
    for t, w in zip(toks, att):
        if t in STOP or (len(t) < 3 and t not in FRIENDLY) or not t.isalpha():
            continue
        scores[t] = scores.get(t, 0.0) + float(w)
    top = sorted(scores.items(), key=lambda kv: -kv[1])[:k]
    return [{"token": t, "label": FRIENDLY.get(t, t), "weight": round(w, 3)} for t, w in top if w >= 0.04]


def phishing_predict(host: str, classical_p: float) -> dict:
    c = _cfg("phishing_dl.json")
    vocab = char_vocab()
    x = np.array([encode_host(host, vocab, c["max_len"])], dtype=np.int64)
    prob, att = _session(c["file"]).run(["prob", "attention"], {"x": x})
    deep_p = float(prob[0])
    sel = c["selected"]
    p = (deep_p + classical_p) / 2 if sel.startswith("hybrid_") else deep_p if sel == "char_cnn" else classical_p
    shown = host[-c["max_len"]:]
    w = att[0][-len(shown):] if shown else []
    return {"p": p, "model": sel, "focus": _top_span(shown, w)}


def _top_span(host, w, width=6):
    """The stretch of the website name the network weighted most (sliding window of `width` letters)."""
    if len(host) <= width:
        return {"start": 0, "end": len(host)} if host else None
    sums = [float(np.sum(w[i:i + width])) for i in range(len(host) - width + 1)]
    i = int(np.argmax(sums))
    return {"start": i, "end": i + width}


def breach_adjust(x, classical_p: float) -> float:
    """Uses the neural network (or the hybrid) only if it beat the tree model on validation."""
    c = _cfg("breach_dl.json")
    if not c or c["selected"].startswith("classical") or not (ART / c["file"]).exists():
        return classical_p
    deep_p = float(_session(c["file"]).run(["prob"], {"x": np.asarray(x, dtype=np.float32)})[0][0])
    return (deep_p + classical_p) / 2 if c["selected"].startswith("hybrid_") else deep_p
