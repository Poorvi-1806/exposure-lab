"""Phishing link checker: website-name (host) features shared by training (ml/train_phishing.py) and serving.

The model looks at the link text only. It never visits the website, because fetching
arbitrary user-supplied URLs from a server is a security risk (SSRF).

Only the host is modelled. In the PhiUSIIL dataset every legitimate URL is a bare homepage
starting "https://www.", while phishing URLs often have paths, so scheme, "www." and path would
be label shortcuts that don't hold in real life. Path-level warnings are rule-based (red_flags).
"""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache
from ipaddress import ip_address

import numpy as np

from . import config

SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.\-]*://")
WWW_RE = re.compile(r"^www\d*\.")
SUSPICIOUS_WORDS = ["login", "log-in", "signin", "sign-in", "verify", "verification", "secure", "account",
                    "update", "confirm", "password", "wallet", "bank", "billing", "invoice", "support",
                    "unlock", "suspend", "bonus", "free", "gift", "prize", "webscr", "ebayisapi"]
SECOND_LEVEL = {"co", "com", "org", "net", "gov", "ac", "edu", "gen", "nic", "res"}

LEXICAL_NAMES = ["host_length", "dots", "subdomain_count", "hyphens", "digits", "digit_ratio",
                 "is_ip", "tld_length", "punycode", "suspicious_words", "entropy",
                 "longest_label", "vowel_ratio", "label_count"]


def normalise(url: str) -> str:
    u = (url or "").strip().lower()
    u = SCHEME_RE.sub("", u)
    u = WWW_RE.sub("", u)
    return u.rstrip("/")


def split_url(norm: str) -> tuple[str, str]:
    """Return (host, rest) from a normalised URL."""
    m = re.match(r"^([^/?#]*)(.*)$", norm)
    host, rest = (m.group(1), m.group(2)) if m else (norm, "")
    host = host.rsplit("@", 1)[-1]            # drop user-info
    return host, rest


def registered_domain(url: str) -> str:
    """Approximate registrable domain, used to keep one site's URLs in a single split."""
    host, _ = split_url(normalise(url))
    host = host.split(":")[0]
    parts = [p for p in host.split(".") if p]
    if len(parts) >= 3 and parts[-2] in SECOND_LEVEL and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def _entropy(s: str) -> float:
    if not s:
        return 0.0
    n = len(s)
    return -sum(c / n * math.log2(c / n) for c in Counter(s).values())


def _is_ip(host: str) -> bool:
    try:
        ip_address(host.split(":")[0].strip("[]"))
        return True
    except ValueError:
        return False


def host_of(url: str) -> str:
    """The website name only: no scheme, no 'www.', no path, query, user-info or port."""
    host, _ = split_url(normalise(url))
    return host.split(":")[0]


def lexical(host: str) -> list[float]:
    labels = [p for p in host.split(".") if p]
    letters = [c for c in host if c.isalpha()]
    digits = sum(c.isdigit() for c in host)
    return [
        len(host), host.count("."), max(len(labels) - 2, 0), host.count("-"), digits,
        digits / max(len(host), 1), float(_is_ip(host)), float(len(labels[-1]) if labels else 0),
        float("xn--" in host), float(sum(w in host for w in SUSPICIOUS_WORDS)), _entropy(host),
        float(max((len(p) for p in labels), default=0)),
        sum(c in "aeiou" for c in letters) / max(len(letters), 1), float(len(labels)),
    ]


# Picklable helpers used inside the sklearn pipeline (module-level on purpose).
def hosts_many(urls) -> list[str]:
    return [host_of(u) for u in urls]


def lexical_matrix(urls) -> np.ndarray:
    return np.array([lexical(host_of(u)) for u in urls], dtype=float)


# ------------------------------------------------------------------ known sites
# Checked BEFORE the model. The training data has no major brands among its legitimate sites
# (and lists google.com only as phishing redirects), so the model alone misjudges famous sites.
# Hand-curated, documented, and kept separate from the model's measured accuracy.
KNOWN_SITES = {
    "google.com", "google.co.in", "youtube.com", "gmail.com", "facebook.com", "instagram.com", "whatsapp.com",
    "x.com", "twitter.com", "linkedin.com", "reddit.com", "wikipedia.org", "amazon.com", "amazon.in",
    "flipkart.com", "myntra.com", "meesho.com", "apple.com", "icloud.com", "microsoft.com", "live.com",
    "outlook.com", "office.com", "github.com", "gitlab.com", "stackoverflow.com", "netflix.com",
    "primevideo.com", "hotstar.com", "spotify.com", "paypal.com", "paytm.com", "phonepe.com", "razorpay.com",
    "onlinesbi.sbi", "sbi.co.in", "hdfcbank.com", "icicibank.com", "axisbank.com", "kotak.com", "npci.org.in",
    "uidai.gov.in", "incometax.gov.in", "india.gov.in", "irctc.co.in", "zomato.com", "swiggy.com",
    "airtel.in", "jio.com", "yahoo.com", "zoom.us", "dropbox.com", "adobe.com", "openai.com", "anthropic.com",
    "claude.ai", "chatgpt.com", "haveibeenpwned.com", "cloudflare.com", "kaggle.com", "coursera.org", "nptel.ac.in",
}
BRANDS = {d.split(".")[0]: d for d in KNOWN_SITES if len(d.split(".")[0]) >= 5}


def known_site(url: str) -> str | None:
    host = host_of(url)
    for d in KNOWN_SITES:
        if host == d or host.endswith("." + d):
            return d
    return None


def lookalike(url: str) -> str | None:
    """A known brand name inside a host that isn't that brand's own domain."""
    if known_site(url):
        return None
    host = host_of(url)
    for brand, domain in BRANDS.items():
        if brand in host:
            return f"It uses the name '{brand}' but isn't {domain}."
    return None


# ------------------------------------------------------------------ serving
PHISHING_MODEL_PATH = config.BASE_DIR / "ml" / "artifacts" / "phishing_model.joblib"
PHISHING_METRICS_PATH = config.BASE_DIR / "ml" / "artifacts" / "phishing_metrics.json"


@lru_cache(maxsize=1)
def bundle():
    import joblib
    return joblib.load(PHISHING_MODEL_PATH)


def available() -> bool:
    return PHISHING_MODEL_PATH.exists()


def red_flags(url: str) -> list[str]:
    """Plain-English observations about the link. Rule-based; shown next to the model's verdict."""
    norm = normalise(url)
    host, rest = split_url(norm)
    hostname = host.split(":")[0]
    out = []
    if _is_ip(hostname):
        out.append("It uses a raw IP address instead of a website name.")
    if "@" in norm:
        out.append("It contains an @ sign, which can hide the real destination.")
    if "xn--" in hostname:
        out.append("The name uses look-alike characters (punycode).")
    if "//" in rest.split("?", 1)[0]:
        out.append("The path contains '//', which is sometimes used to disguise a redirect.")
    if max(len([p for p in hostname.split('.') if p]) - 2, 0) >= 3:
        out.append("It has many sub-domains, a common way to imitate a real site.")
    words = [w for w in SUSPICIOUS_WORDS if w in norm]
    if words:
        out.append("It contains words often used in phishing: " + ", ".join(words[:4]) + ".")
    if len(norm) > 90:
        out.append("It is unusually long.")
    if hostname.count("-") >= 2:
        out.append("The website name has several hyphens.")
    return out


def check(url: str) -> dict:
    b = bundle()
    p_phish = float(b["model"].predict_proba([url])[0, 1])
    model = {"name": b["model_name"], "test_accuracy": round(b["test_metrics"]["accuracy"], 4)}
    focus = None
    from . import dl
    if dl.phishing_ready():
        d = dl.phishing_predict(host_of(url), p_phish)
        p_phish, focus = d["p"], d["focus"]
        model = {"name": d["model"], "test_accuracy": round(dl._cfg("phishing_dl.json")["test_accuracy"], 4)}
    known = known_site(url)
    flags = red_flags(url)
    look = lookalike(url)
    if look:
        flags.insert(0, look)
        p_phish = max(p_phish, 0.8)
    if known:
        verdict, source = "known website", "known-sites list"
    else:
        verdict = "likely phishing" if p_phish >= 0.8 else "suspicious" if p_phish >= 0.5 else "looks safe"
        source = "look-alike rule + model" if look else "model"
    return {
        "decided_by": source,
        "known_site": known,
        "url": url,
        "phishing_probability": round(p_phish, 3),
        "verdict": verdict,
        "red_flags": flags if not known else
            [f"Known site: {known}. Check the spelling closely."] + flags,
        "website": host_of(url),
        "note": "Judges the website name only. When in doubt, type the address yourself.",
        "focus": focus,
        "model": model,
    }
