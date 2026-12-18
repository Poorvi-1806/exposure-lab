"""Background monitoring: re-scan watched identities and raise alerts for new exposures."""
from __future__ import annotations

import json
import logging

from apscheduler.schedulers.background import BackgroundScheduler

from . import config, crypto, hub, sources
from .db import connect, identity_dict, now

log = logging.getLogger("monitor")
_scheduler: BackgroundScheduler | None = None


def add_alert(identity_id: int, severity: str, title: str, body: str, demo: bool = False) -> None:
    with connect() as c:
        cur = c.execute("INSERT INTO alerts(identity_id,created_at,severity,title,body,demo) VALUES(?,?,?,?,?,?)",
                        (identity_id, now(), severity, title, body, int(demo)))
        alert_id = cur.lastrowid
    # push it to any open browser tab at once (WebSocket); polling remains the fallback
    hub.notify(identity_id, {"type": "alert", "id": alert_id, "severity": severity, "title": title})


def check_identity(identity: dict, extra_demo: list[str] | None = None, result: dict | None = None) -> int:
    """Scan breaches for one identity; alert on any breach not seen before. Returns # new."""
    demo = bool(identity.get("demo", 1))
    if result is None:
        result = sources.scan_breaches(identity, demo=demo, extra_demo=extra_demo)
    if result["status"] != "ok":
        return 0
    prefix = "demo:" if demo else "live:"       # demo and live histories never mix
    stored = set(json.loads(identity.get("known_breaches") or "[]"))
    seen = {s[len(prefix):] for s in stored if s.startswith(prefix)}
    current = [b["Name"] for b in result["items"]]
    new = [b for b in result["items"] if b["Name"] not in seen]
    if seen:  # first scan establishes a baseline, no alert storm
        for b in new:
            classes = ", ".join((b.get("DataClasses") or [])[:4]).lower()
            add_alert(identity["id"], "high" if "Passwords" in (b.get("DataClasses") or []) else "medium",
                      f"New exposure: {b.get('Title', b['Name'])}",
                      f"Your details appeared in the {b.get('Title', b['Name'])} breach ({classes}). Open the scan to see what to do.",
                      demo=demo)
    with connect() as c:
        c.execute("UPDATE identities SET known_breaches=?, last_scan_at=? WHERE id=?",
                  (json.dumps(sorted(stored | {prefix + n for n in current})), now(), identity["id"]))
    return len(new) if seen else 0


def run_monitor_cycle() -> dict:
    with connect() as c:
        rows = c.execute("SELECT * FROM identities WHERE monitor=1 AND verified_at IS NOT NULL").fetchall()
    watched = []
    for r in rows:
        try:
            watched.append(identity_dict(r))
        except crypto.InvalidToken:
            log.warning("monitor skipped identity %s: data key changed", r["id"])
    total = 0
    for ident in watched:
        try:
            total += check_identity(ident)
        except Exception as exc:  # one bad identity must not stop the cycle
            log.warning("monitor failed for %s: %s", ident["id"], exc)
    log.info("monitor cycle: %d identities, %d new exposures", len(watched), total)
    return {"checked": len(watched), "new": total}


def refresh_catalogue() -> None:
    try:
        n = sources.refresh_catalogue_from_hibp()
        log.info("catalogue refreshed: %d breaches", n)
    except Exception as exc:
        log.warning("catalogue refresh skipped: %s", exc)


def start() -> None:
    global _scheduler
    if not config.ENABLE_SCHEDULER or _scheduler:
        return
    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(run_monitor_cycle, "interval", minutes=config.MONITOR_INTERVAL_MINUTES,
                       id="monitor", max_instances=1, coalesce=True)
    _scheduler.add_job(refresh_catalogue, "interval", hours=24, id="catalogue", max_instances=1)
    _scheduler.start()


def stop() -> None:
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def next_run_iso() -> str | None:
    if not _scheduler:
        return None
    job = _scheduler.get_job("monitor")
    return job.next_run_time.isoformat() if job and job.next_run_time else None
