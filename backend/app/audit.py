"""Audit trail. Records who did what, using a pseudonymous label (u_7f3a…c1) only:
never an email, phone number, photo, message text or face code."""
from __future__ import annotations

import csv
import io

from . import crypto
from .db import connect, now


def log(identity: dict | None, action: str, result: str = "") -> None:
    actor = crypto.actor_label(identity["value_hash"]) if identity else "anonymous"
    with connect() as c:
        c.execute("INSERT INTO audit_log(at,actor,action,result) VALUES(?,?,?,?)",
                  (now(), actor, action[:80], result[:160]))


def log_actor(actor: str, action: str, result: str = "") -> None:
    with connect() as c:
        c.execute("INSERT INTO audit_log(at,actor,action,result) VALUES(?,?,?,?)",
                  (now(), actor, action[:80], result[:160]))


def recent(limit: int = 50) -> list[dict]:
    with connect() as c:
        return [dict(r) for r in c.execute(
            "SELECT id,at,actor,action,result FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))]


def to_csv(limit: int = 5000) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "time_utc_epoch", "actor", "action", "result"])
    for r in recent(limit):
        w.writerow([r["id"], round(r["at"], 3), r["actor"], r["action"], r["result"]])
    return buf.getvalue()
