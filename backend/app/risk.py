"""Risk engine.

Two layers, kept deliberately separate so the UI can be honest about each:
  * ML layer   - the trained classifier estimates, for each breach that leaked
                 passwords, the probability they were stored weakly (crackable).
                 If HIBP's own description already states the storage method,
                 that confirmed fact is used instead of the prediction.
  * Score layer- a documented, transparent formula turns exposures into a
                 0-100 score and a level: Safe / Low / Moderate / High Danger.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from functools import lru_cache

import joblib
import numpy as np

from . import config
from .features import breach_features, storage_label

SCALE = 140  # raw points at which the score reaches ~63/100
LEVELS = [(15, "Safe"), (40, "Low"), (70, "Moderate"), (101, "High Danger")]

CATEGORY_RULES = {
    "passwords": ["passwords"],
    "account_secrets": ["password hints", "security questions", "auth tokens"],
    "financial_ids": ["credit card", "bank account", "passport", "government issued",
                      "social security", "tax", "payment histor", "credit status"],
    "home_address": ["physical addresses", "latitude and longitude"],
    "phone_numbers": ["phone numbers"],
    "birth_date": ["dates of birth"],
}
POINTS = {"account_secrets": 10, "financial_ids": 22, "home_address": 12,
          "phone_numbers": 9, "birth_date": 5}
SENSITIVE_APP_SHARES = {"Location", "Payment info", "Health data", "Contacts"}
PLAIN_NAMES = {"passwords": "passwords", "account_secrets": "security answers or login tokens",
               "financial_ids": "card, bank or ID numbers", "home_address": "home address",
               "phone_numbers": "phone number", "birth_date": "date of birth"}


@lru_cache(maxsize=1)
def model_bundle():
    return joblib.load(config.MODEL_PATH)


def categorise(data_classes: list[str]) -> set[str]:
    out = set()
    for dc in data_classes:
        low = dc.lower()
        for cat, keys in CATEGORY_RULES.items():
            if any(k in low for k in keys):
                out.add(cat)
    return out


def weak_storage(breach: dict) -> tuple[float, str]:
    """Return (probability passwords are crackable, source: 'confirmed'|'model')."""
    lab = storage_label(breach.get("Description", ""))
    if lab is not None:
        return float(lab), "confirmed"
    bundle = model_bundle()
    x = np.array([breach_features(breach)])
    return float(bundle["model"].predict_proba(x)[0, 1]), "model"


def _age_years(date_str: str | None) -> float:
    try:
        d = datetime.strptime((date_str or "")[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - d).days / 365.25
    except ValueError:
        return 10.0


def _recency(age: float) -> float:
    return 1.0 if age <= 2 else 0.8 if age <= 5 else 0.6


def _fmt_month(date_str: str) -> str:
    try:
        return datetime.strptime(date_str[:10], "%Y-%m-%d").strftime("%B %Y")
    except ValueError:
        return "an unknown date"


def assess(breaches: list[dict], public: dict, apps: list[dict], done: set[str]) -> dict:
    two_fa = "2fa" in done
    breakdown = {k: 0 for k in PLAIN_NAMES}
    breach_cards, raw_b = [], 0.0

    for b in breaches:
        cats = categorise(b.get("DataClasses") or [])
        for cat in cats:
            breakdown[cat] += 1
        pts, p_weak, src = 0.0, None, None
        if "passwords" in cats:
            p_weak, src = weak_storage(b)
            pw = 14 + 22 * p_weak
            if f"password:{b['Name']}" in done:
                pw *= 0.25
            if two_fa:
                pw *= 0.6
            pts += pw
        pts += sum(POINTS[c] for c in cats if c in POINTS) + 2
        age = _age_years(b.get("BreachDate"))
        pts *= _recency(age)
        raw_b += pts

        exposed = ", ".join((b.get("DataClasses") or [])[:6]).lower()
        if p_weak is None:
            pw_line = "No passwords were in this leak."
        elif src == "confirmed" and p_weak >= 0.5:
            pw_line = "Have I Been Pwned reports the passwords were stored in an easy-to-crack way. Treat that old password as known to criminals."
        elif src == "confirmed":
            pw_line = "Passwords were stored with a strong method, which slows attackers down - but changing it is still wise."
        else:
            pw_line = (f"How the passwords were stored wasn't published. Our model estimates a "
                       f"{round(p_weak * 100)}% chance they were easy to crack.")
        breach_cards.append({
            "name": b["Name"], "title": b.get("Title", b["Name"]), "domain": b.get("Domain") or "",
            "breach_date": b.get("BreachDate"), "pwn_count": b.get("PwnCount"),
            "data_classes": b.get("DataClasses") or [], "categories": sorted(cats),
            "weak_password_probability": None if p_weak is None else round(p_weak, 3),
            "weak_password_source": src, "points": round(pts, 1),
            "explainer": f"In {_fmt_month(b.get('BreachDate') or '')}, {b.get('Title', b['Name'])} was breached. "
                         f"It exposed {exposed}. {pw_line}",
            "password_changed": f"password:{b['Name']}" in done,
        })

    brokers_found = public.get("found_count", 0)
    pastes = len(public.get("pastes") or [])
    raw_p = brokers_found * 7 + min(pastes, 3) * 6
    if brokers_found:
        breakdown["home_address"] += brokers_found      # people-search pages list addresses
        breakdown["phone_numbers"] += brokers_found

    raw_a = 0.0
    for a in apps:
        shares = set(a.get("data_shared") or [])
        raw_a += 2.5 * len(shares & SENSITIVE_APP_SHARES) + 0.8 * len(shares - SENSITIVE_APP_SHARES)
        if "Payment info" in shares:
            breakdown["financial_ids"] += 1
        if "Phone number" in shares:
            breakdown["phone_numbers"] += 1

    raw = raw_b + raw_p + raw_a
    score = round(100 * (1 - math.exp(-raw / SCALE)))
    level = next(name for cut, name in LEVELS if score < cut)

    summary = {
        "Safe": "We found little about you that's out in the open. Keep monitoring switched on.",
        "Low": "A few of your details are out there, but nothing urgent. A couple of quick fixes will close the gaps.",
        "Moderate": "Enough of your details are exposed that someone could try to get into your accounts or impersonate you. Work through the steps below.",
        "High Danger": "Sensitive details like passwords, contact info or financial data are exposed. Change passwords and turn on two-step login today.",
    }[level]

    breach_cards.sort(key=lambda c: -c["points"])
    return {
        "score": score, "level": level, "summary": summary,
        "components": {"breaches": round(raw_b, 1), "public_web": round(raw_p, 1), "apps": round(raw_a, 1)},
        "breakdown": [{"key": k, "label": PLAIN_NAMES[k], "count": v} for k, v in breakdown.items()],
        "breaches": breach_cards,
        "two_factor_enabled": two_fa,
        "model": {"name": model_bundle()["model_name"],
                  "test_accuracy": round(model_bundle()["test_metrics"]["accuracy"], 3),
                  "test_roc_auc": round(model_bundle()["test_metrics"]["roc_auc"], 3)},
    }


def timeline(breaches: list[dict], apps: list[dict]) -> list[dict]:
    ev = [{"date": (b.get("BreachDate") or "")[:10], "type": "breach", "label": b.get("Title", b["Name"]),
           "detail": f"{len(b.get('DataClasses') or [])} kinds of data leaked"} for b in breaches]
    ev += [{"date": a.get("connected_on") or "", "type": "app", "label": a["name"],
            "detail": "Shared: " + ", ".join(a.get("data_shared") or [])} for a in apps]
    return sorted([e for e in ev if e["date"]], key=lambda e: e["date"])


# --------------------------------------------------------------- "what attackers can do"
# Worked out from the leaked data types alone, so it needs no manual input and works in
# demo and live mode. Fixes point to official Indian services (verified Dec 2026).
_FIX = {
    "twofa": {"text": "Turn on two-step login: the guide in \"What to do next\" shows where, for Gmail, WhatsApp, Instagram and Amazon.", "anchor": "steps"},
    "typeit": {"text": "Type the website address yourself instead of tapping links in emails, even ones that use your name."},
    "reuse": {"text": "If you reused a leaked password anywhere, change it there today, starting with your email."},
    "pwcheck": {"text": "Check whether a password has leaked, using the password checker on this page.", "anchor": "steps"},
    "dnd": {"text": "Block promotional calls and SMS: call or SMS 1909, or use the TRAI DND app.",
            "url": "https://trai.gov.in/faqcategory/unsolicited-commercial-communicationsucc"},
    "chakshu": {"text": "Report scam calls, SMS and WhatsApp messages on Sanchar Saathi (Chakshu).",
                "url": "https://www.sancharsaathi.gov.in/"},
    "truecaller": {"text": "Unlist your number from Truecaller so strangers can't see your name.",
                   "url": "https://www.truecaller.com/unlisting"},
    "tafcop": {"text": "See every mobile connection issued in your name, and disconnect any you didn't take, on Sanchar Saathi.",
               "url": "https://www.sancharsaathi.gov.in/"},
    "aadhaar": {"text": "Lock your Aadhaar biometrics on myAadhaar or the mAadhaar app.",
                "url": "https://myaadhaar.uidai.gov.in/"},
    "credit": {"text": "Check your credit report for loans or cards you never applied for."},
    "bank": {"text": "Watch your bank and card statements, and tell your bank if anything looks wrong."},
    "msgcheck": {"text": "Paste suspicious texts or links into the checker on this page before acting on them.", "anchor": "checkers"},
    "otp": {"text": "Never share an OTP, PIN or card number on a call, SMS or WhatsApp, whoever claims to be asking."},
    "courier": {"text": "Don't pay or share OTPs for 'failed deliveries' or 'parcel held at customs' calls."},
}

_SCENARIOS = [
    {"id": "takeover", "title": "Someone logs into your accounts",
     "what": "Criminals try leaked email-and-password pairs on other sites. If you reused that password, they get in.",
     "needs": lambda dc: "Passwords" in dc, "fixes": ["reuse", "twofa", "pwcheck"]},
    {"id": "scamcalls", "title": "Scam calls and SMS",
     "what": "Leaked phone numbers end up on scammers' call lists: fake KYC updates, courier problems, loan offers and 'police' calls.",
     "needs": lambda dc: "Phone numbers" in dc, "fixes": ["dnd", "chakshu", "truecaller", "msgcheck"]},
    {"id": "simswap", "title": "A SIM taken out in your name",
     "what": "Your number together with your name or date of birth helps fraudsters pass KYC for a new SIM, then receive your OTPs.",
     "needs": lambda dc: "Phone numbers" in dc and ({"Names", "Dates of birth", "Government issued IDs"} & dc),
     "fixes": ["tafcop", "otp"]},
    {"id": "identity", "title": "Loans or accounts opened as you",
     "what": "ID numbers, date of birth and address are what fraudsters need to apply for loans or open accounts in your name.",
     "needs": lambda dc: bool({"Government issued IDs", "Passport numbers", "Tax numbers"} & dc)
              or {"Dates of birth", "Physical addresses", "Names"} <= dc,
     "fixes": ["aadhaar", "credit"]},
    {"id": "money", "title": "Payment and banking fraud",
     "what": "Leaked card, bank or investment details make fake calls from 'your bank' far more convincing.",
     "needs": lambda dc: any(k in " ".join(dc).lower() for k in ("credit card", "bank account", "financial", "payment")),
     "fixes": ["bank", "otp"]},
    {"id": "phishing", "title": "Convincing fake emails",
     "what": "Your name and email let scammers send personal-looking emails that link to fake login pages.",
     "needs": lambda dc: "Email addresses" in dc, "fixes": ["typeit", "msgcheck"]},
    {"id": "doorstep", "title": "Courier and doorstep scams",
     "what": "Your home address lets scammers invent believable 'parcel' or 'delivery' problems.",
     "needs": lambda dc: "Physical addresses" in dc, "fixes": ["courier", "otp"]},
]


def threats(breaches: list[dict]) -> list[dict]:
    out = []
    for sc in _SCENARIOS:
        hits = [b for b in breaches if sc["needs"](set(b.get("DataClasses") or []))]
        if not hits:
            continue
        weak = any((storage_label(b.get("Description", "")) or 0) == 1 for b in hits) if sc["id"] == "takeover" else False
        if sc["id"] == "takeover":
            level = "high" if weak or len(hits) >= 3 else "mid"
        elif sc["id"] in ("identity", "money", "simswap"):
            level = "high" if len(hits) >= 2 else "mid"
        else:
            level = "mid" if len(hits) >= 3 else "low"
        out.append({"id": sc["id"], "title": sc["title"], "what": sc["what"], "level": level,
                    "count": len(hits), "from": [b.get("Title", b["Name"]) for b in hits][:4],
                    "fixes": [_FIX[f] for f in sc["fixes"]]})
    order = {"high": 0, "mid": 1, "low": 2}
    return sorted(out, key=lambda t: (order[t["level"]], -t["count"]))
