"""Scam SMS checker: text features shared by training (ml/train_sms.py) and serving."""
from __future__ import annotations

import re
from functools import lru_cache

from . import config

SMS_MODEL_PATH = config.BASE_DIR / "ml" / "artifacts" / "sms_model.joblib"
SMS_METRICS_PATH = config.BASE_DIR / "ml" / "artifacts" / "sms_metrics.json"

URGENCY = ["urgent", "immediately", "act now", "final notice", "expires", "last chance", "limited time", "suspended", "blocked"]
REWARD = ["won", "winner", "prize", "claim", "reward", "free", "bonus", "cash", "lottery", "lucky draw", "gift", "offer"]
ACTIONS = ["click", "call now", "text back", "reply", "verify", "kyc", "update your", "otp", "pin", "bank details", "link"]


def template_key(text: str) -> str:
    """Lower-cased text with numbers and spacing normalised. Messages that share a key are
    copies of one template, and are kept together so no template sits in two splits."""
    t = (text or "").lower()
    t = re.sub(r"\d+", "0", t)
    return re.sub(r"\s+", " ", t).strip()


def clean_text(text: str) -> str:
    """Model input: lower-case, with links, phone-like numbers and amounts mapped to tokens,
    so the model learns 'contains a premium-rate number' rather than one specific number."""
    t = (text or "").lower()
    t = re.sub(r"(https?://\S+|www\.\S+|\b\S+\.(?:com|co\.uk|net|org|in|biz|info)\S*)", " urltoken ", t)
    t = re.sub(r"(?:[£$€₹]|\b(?:rs|inr)\.?)\s?\d[\d,.]*", " moneytoken ", t)
    t = re.sub(r"\b\d{5,}\b", " longnumtoken ", t)
    t = re.sub(r"\d+", " 0 ", t)
    return re.sub(r"\s+", " ", t).strip()


def clean_many(texts) -> list[str]:
    return [clean_text(t) for t in texts]


@lru_cache(maxsize=1)
def bundle():
    import joblib
    return joblib.load(SMS_MODEL_PATH)


def available() -> bool:
    return SMS_MODEL_PATH.exists()


def red_flags(text: str) -> list[str]:
    low = (text or "").lower()
    out = []
    if any(w in low for w in URGENCY):
        out.append("Rushes you (urgent, blocked).")
    if any(re.search(rf"\b{re.escape(w)}\b", low) for w in REWARD):
        out.append("Promises a prize or cash.")
    if re.search(r"https?://|www\.|\b(bit\.ly|tinyurl\.com|t\.co|goo\.gl|cutt\.ly|rb\.gy|is\.gd)\b|"
                 r"\b\S+\.(com|in|net|org|biz|info|xyz|top|ly|me|io|co|online|site|link|click)\b", low):
        out.append("Has a link.")
    if re.search(r"\b(otp|pin|password|cvv|kyc|bank details)\b", low):
        out.append("Mentions OTP, PIN, KYC or bank details.")
    if re.search(r"\b\d{5,}\b", low):
        out.append("Has a long number to call or text.")
    return out


def check(text: str) -> dict:
    b = bundle()
    p = float(b["model"].predict_proba([text])[0, 1])
    model = {"name": b["model_name"], "test_accuracy": round(b["test_metrics"]["accuracy"], 4)}
    focus = []
    from . import dl
    if dl.sms_ready():
        d = dl.sms_predict(text, p)
        p, focus = d["p"], d["focus"]
        model = {"name": d["model"], "test_accuracy": round(dl._cfg("sms_dl.json")["test_accuracy"], 4)}
    flags = red_flags(text)
    verdict = "likely scam" if p >= 0.8 else "suspicious" if p >= 0.5 else "looks normal"
    decided_by = "AI model"
    if verdict == "looks normal" and len(flags) >= 2:      # safety net: two or more warning signs
        verdict, decided_by = "suspicious", "warning-sign rules"
    return {
        "scam_probability": round(p, 3), "verdict": verdict, "decided_by": decided_by, "red_flags": flags,
        "note": "Never share an OTP, PIN or card number, whoever asks.",
        "focus": focus,
        "model": model,
    }
