"""Shared feature engineering for the breach password-storage model.

Used identically by ml/train.py (training) and app/risk.py (serving), so the
model always sees the same columns in the same order.

IMPORTANT (leakage rule): the training *label* is derived from the free-text
``Description`` field. Features therefore NEVER read Description, Title, Name,
LogoPath or ModifiedDate - only structured metadata.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Iterable

import numpy as np

# ---------------------------------------------------------------- labelling
WEAK_RE = re.compile(
    r"plain ?text|clear ?text|unsalted|\bMD5\b|\bSHA-?1\b|base64|reversibl",
    re.IGNORECASE,
)
STRONG_RE = re.compile(
    r"bcrypt|argon2?|\bscrypt\b|PBKDF2|SHA-?512 ?crypt|sha512crypt",
    re.IGNORECASE,
)


def storage_label(description: str) -> int | None:
    """1 = passwords stored weakly (crackable), 0 = strong slow hash, None = unknown.

    Rule: any mention of a weak scheme wins ("MD5 or bcrypt" -> weak, because
    part of the user base is crackable). Strong only if no weak scheme is named.
    """
    text = re.sub(r"<[^>]+>", " ", description or "")
    if WEAK_RE.search(text):
        return 1
    if STRONG_RE.search(text):
        return 0
    return None


# ---------------------------------------------------------------- features
# Data classes used as binary indicators. "Email addresses" and "Passwords"
# are excluded: every training row has passwords, ~all have emails.
DATA_CLASS_FEATURES = [
    "Names", "Usernames", "IP addresses", "Phone numbers", "Physical addresses",
    "Dates of birth", "Genders", "Geographic locations", "Purchases",
    "Website activity", "Job titles", "Social media profiles", "Employers",
    "Private messages", "Partial credit card data", "Device information",
    "Salutations", "Government issued IDs", "Browser user agent details",
    "Spoken languages", "Profile photos", "Income levels", "Support tickets",
    "Bios", "Education levels", "Bank account numbers",
    "Security questions and answers", "Passport numbers", "Auth tokens",
    "Password hints", "Credit cards", "Instant messenger identities",
]
FLAG_FEATURES = ["IsVerified", "IsSensitive", "IsSpamList", "IsMalware",
                 "IsStealerLog", "IsFabricated", "IsRetired", "IsSubscriptionFree"]
TLD_GROUPS = ["com", "net", "org", "ru", "cn", "io", "uk", "de", "fr", "br", "in"]

NUMERIC_FEATURES = ["breach_year", "log_pwn_count", "log_disclosure_lag_days",
                    "n_data_classes", "has_domain", "has_disclosure_url"]

FEATURE_NAMES: list[str] = (
    NUMERIC_FEATURES
    + [f"flag_{f}" for f in FLAG_FEATURES]
    + [f"tld_{t}" for t in TLD_GROUPS] + ["tld_other"]
    + [f"dc_{d.lower().replace(' ', '_')}" for d in DATA_CLASS_FEATURES]
)


def _parse_date(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=timezone.utc)
    except ValueError:
        try:
            return datetime.strptime(s[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def breach_features(b: dict) -> list[float]:
    breach_dt = _parse_date(b.get("BreachDate"))
    added_dt = _parse_date(b.get("AddedDate"))
    lag = (added_dt - breach_dt).days if (breach_dt and added_dt) else 0
    domain = (b.get("Domain") or "").lower().strip()
    tld = domain.rsplit(".", 1)[-1] if "." in domain else ""
    classes = set(b.get("DataClasses") or [])

    row: list[float] = [
        float(breach_dt.year if breach_dt else 2015),
        math.log10(max(int(b.get("PwnCount") or 0), 0) + 1),
        math.log10(max(lag, 0) + 1),
        float(len(classes)),
        1.0 if domain else 0.0,
        1.0 if b.get("DisclosureUrl") else 0.0,
    ]
    row += [1.0 if b.get(f) else 0.0 for f in FLAG_FEATURES]
    row += [1.0 if tld == t else 0.0 for t in TLD_GROUPS]
    row.append(1.0 if (tld and tld not in TLD_GROUPS) else 0.0)
    row += [1.0 if d in classes else 0.0 for d in DATA_CLASS_FEATURES]
    return row


def feature_matrix(breaches: Iterable[dict]) -> np.ndarray:
    return np.array([breach_features(b) for b in breaches], dtype=float)
