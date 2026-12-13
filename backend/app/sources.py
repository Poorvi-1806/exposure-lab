"""The three exposure sources.

1. Data breaches   - live: HIBP /breachedaccount (needs HIBP_API_KEY, email only)
                     demo: real breaches sampled deterministically from the public
                           catalogue, clearly labelled as NOT a lookup of the user.
2. Public web      - live: HIBP /pasteaccount (paste sites) + a guided people-search
                           broker self-check the user records (no scraping).
3. Connected apps  - user-recorded inventory with links to the real permission pages
                     (no consumer API exposes third-party grants to outside apps).
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from functools import lru_cache
from urllib.parse import quote

import httpx

from . import config
from .db import connect

# --------------------------------------------------------------- catalogue
@lru_cache(maxsize=1)
def catalogue() -> dict[str, dict]:
    data = json.loads(config.CATALOGUE_PATH.read_text(encoding="utf-8"))
    return {b["Name"]: b for b in data}


def reload_catalogue() -> None:
    catalogue.cache_clear()


def refresh_catalogue_from_hibp() -> int:
    """Unauthenticated, free endpoint. Called daily by the scheduler (live hosting)."""
    r = httpx.get(f"{config.HIBP_BASE}/breaches", timeout=30,
                  headers={"user-agent": config.HIBP_USER_AGENT})
    r.raise_for_status()
    data = r.json()
    if isinstance(data, list) and len(data) > 100:
        config.CATALOGUE_PATH.write_text(json.dumps(data), encoding="utf-8")
        reload_catalogue()
    return len(data)


def _hibp_get(path: str):
    r = httpx.get(f"{config.HIBP_BASE}{path}", timeout=20, headers={
        "hibp-api-key": config.HIBP_API_KEY, "user-agent": config.HIBP_USER_AGENT})
    if r.status_code == 404:
        return []
    if r.status_code == 401:
        raise RuntimeError("HIBP rejected the API key.")
    if r.status_code == 403:
        raise RuntimeError("Your HIBP subscription tier doesn't include this search.")
    if r.status_code == 429:
        raise RuntimeError("HIBP rate limit reached - try again in a minute.")
    r.raise_for_status()
    return r.json()


# --------------------------------------------------------------- 1. breaches
INDIA_RE = re.compile(r"\bIndia(n)?\b")
INDIA_DOMAINS = (".co.in", ".gov.in", ".org.in", ".ac.in", ".net.in")


def is_indian(b: dict) -> bool:
    """Indian company or service: HIBP's description says so, or an India-only domain."""
    desc = re.sub(r"<[^>]+>", " ", b.get("Description") or "")
    dom = (b.get("Domain") or "").lower()
    return bool(INDIA_RE.search(desc)) or dom.endswith(INDIA_DOMAINS)


def _demo_breaches(identity_value: str, extra: list[str] | None = None) -> list[dict]:
    """Demo mode shows real breaches of Indian companies, picked deterministically per address."""
    cat = catalogue()
    seed = int(hashlib.sha256(identity_value.encode()).hexdigest(), 16) % (2**32)
    rng = random.Random(seed)
    pool = sorted(n for n, b in cat.items()
                  if b.get("IsVerified") and not b.get("IsSensitive") and not b.get("IsSpamList") and is_indian(b))
    picks = rng.sample(pool, k=min(5, len(pool)))
    for e in extra or []:
        if e in cat and e not in picks:
            picks.append(e)
    return [cat[n] for n in picks]


def scan_breaches(identity: dict, demo: bool, extra_demo: list[str] | None = None) -> dict:
    if demo:
        return {"mode": "demo", "status": "ok", "items": _demo_breaches(identity["value"], extra_demo),
                "note": "Sample breaches of Indian companies from the public HIBP catalogue. This is NOT a lookup of your address."}
    if not config.HIBP_API_KEY:
        return {"mode": "live", "status": "unavailable", "items": [],
                "note": "Live breach search needs an HIBP API key (HIBP_API_KEY). Switch on demo data to explore."}
    if config.DEMO_OTP:
        # Codes are shown on screen in demo mode, so ownership isn't really proven.
        # Never run real lookups then, or anyone could check anyone's address.
        return {"mode": "live", "status": "unavailable", "items": [],
                "note": "Live breach search is switched off while sign-in codes are in demo mode, so nobody can look up "
                        "someone else's address. Set up email (SMTP) to enable it."}
    try:
        # HIBP matches phone numbers as plain digits with country code (e.g. 919876543210)
        account = identity["value"].lstrip("+") if identity["kind"] == "phone" else identity["value"]
        names = _hibp_get(f"/breachedaccount/{quote(account)}?truncateResponse=false")
        cat = catalogue()
        items = [cat.get(b["Name"], b) for b in names]
        return {"mode": "live", "status": "ok", "items": items,
                "note": "Live results from Have I Been Pwned. Every breach is shown, Indian or not, so nothing risky is hidden."}
    except Exception as exc:
        return {"mode": "live", "status": "error", "items": [], "note": str(exc)}


# --------------------------------------------------------------- 2. public web
# Caller-ID apps and directories used widely in India. Truecaller's unlisting page is
# linked directly; for the others we link a search for their official opt-out page,
# because hard-coded opt-out URLs go stale.
BROKERS = [
    {"id": "truecaller", "name": "Truecaller", "domain": "truecaller.com", "region": "Caller ID app",
     "opt_out_url": "https://www.truecaller.com/unlisting"},
    {"id": "hiya", "name": "Hiya", "domain": "hiya.com", "region": "Caller ID app"},
    {"id": "whoscall", "name": "Whoscall", "domain": "whoscall.com", "region": "Caller ID app"},
    {"id": "justdial", "name": "Justdial", "domain": "justdial.com", "region": "Business directory, if you run a business"},
]


def _google(q: str) -> str:
    return "https://www.google.com/search?q=" + quote(q)


def scan_public_web(identity: dict, demo: bool) -> dict:
    """Paste sites only (HIBP). Caller-ID apps are handled as fixes in risk.threats()."""
    v = identity["value"]
    pastes, paste_note, mode = [], "", "demo" if demo else "live"
    if demo:
        paste_note = "Paste-site results appear in live mode."
    elif identity["kind"] == "email" and config.HIBP_API_KEY and not config.DEMO_OTP:
        try:
            pastes = _hibp_get(f"/pasteaccount/{quote(v)}") or []
            paste_note = "Live paste-site results from Have I Been Pwned."
        except Exception as exc:
            paste_note = str(exc)
    else:
        paste_note = ("Paste-site search works for email addresses only." if identity["kind"] != "email"
                      else "Paste-site search needs an HIBP API key.")

    # The manual caller-ID checklist and self-search links were removed from the UI:
    # nobody can tell from here whether they're "listed", so they no longer affect the score.
    return {"mode": mode, "pastes": pastes, "paste_note": paste_note, "found_count": 0}


def set_broker_status(identity_id: int, broker: str, status: str) -> None:
    if broker not in {b["id"] for b in BROKERS} or status not in {"found", "clear", "removed", "unchecked"}:
        raise ValueError("unknown broker or status")
    with connect() as c:
        if status == "unchecked":
            c.execute("DELETE FROM broker_checks WHERE identity_id=? AND broker=?", (identity_id, broker))
        else:
            c.execute("INSERT OR REPLACE INTO broker_checks VALUES(?,?,?)", (identity_id, broker, status))


# --------------------------------------------------------------- 3. connected apps
PERMISSION_PAGES = [
    {"provider": "Google", "url": "https://myaccount.google.com/connections"},
    {"provider": "Microsoft", "url": "https://account.live.com/consent/Manage"},
    {"provider": "GitHub", "url": "https://github.com/settings/applications"},
]
SHARE_TYPES = ["Email", "Contacts", "Location", "Calendar", "Files", "Phone number", "Payment info", "Health data"]


def scan_apps(identity: dict, demo: bool) -> dict:
    with connect() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT id,name,connected_on,data_shared,demo FROM apps WHERE identity_id=? ORDER BY connected_on",
            (identity["id"],))]
    items = [{**r, "data_shared": json.loads(r["data_shared"]), "demo": bool(r["demo"])}
             for r in rows if demo or not r["demo"]]
    return {"mode": "demo" if demo else "live", "items": sorted(items, key=lambda a: a.get("connected_on") or ""),
            "permission_pages": PERMISSION_PAGES, "share_types": SHARE_TYPES}


def add_app(identity_id: int, name: str, connected_on: str | None, data_shared: list[str]) -> None:
    shared = [d for d in data_shared if d in SHARE_TYPES]
    with connect() as c:
        c.execute("INSERT INTO apps(identity_id,name,connected_on,data_shared) VALUES(?,?,?,?)",
                  (identity_id, name.strip()[:80], connected_on, json.dumps(shared)))


def delete_app(identity_id: int, app_id: int) -> None:
    with connect() as c:
        c.execute("DELETE FROM apps WHERE id=? AND identity_id=?", (app_id, identity_id))
