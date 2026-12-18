"""SQLite storage (stdlib only). One file, created on first start.

Emails and phone numbers are never stored in plain text: `identities.value` and
`otps.identity_value` hold a blind index (keyed hash) and `identities.value_enc`
holds the encrypted value. See crypto.py.
"""
import sqlite3
import time
from contextlib import contextmanager

from . import config, crypto

SCHEMA = """
CREATE TABLE IF NOT EXISTS identities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,               -- 'email' | 'phone'
    value TEXT NOT NULL UNIQUE,       -- blind index 'vh:...', never the plain value
    value_enc TEXT,                   -- Fernet-encrypted email / phone
    verified_at REAL,
    monitor INTEGER DEFAULT 0,
    demo INTEGER DEFAULT 1,
    last_scan_at REAL,
    known_breaches TEXT DEFAULT '[]'  -- JSON list of breach names seen so far
);
CREATE TABLE IF NOT EXISTS otps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    identity_value TEXT NOT NULL,     -- blind index
    code_hash TEXT NOT NULL,
    magic_hash TEXT NOT NULL,
    expires_at REAL NOT NULL,
    attempts INTEGER DEFAULT 0,
    used INTEGER DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    identity_id INTEGER NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS apps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    identity_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    connected_on TEXT,
    data_shared TEXT DEFAULT '[]',
    demo INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS broker_checks (
    identity_id INTEGER NOT NULL,
    broker TEXT NOT NULL,
    status TEXT NOT NULL,             -- 'found' | 'clear' | 'removed'
    PRIMARY KEY (identity_id, broker)
);
CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    identity_id INTEGER NOT NULL,
    created_at REAL NOT NULL,
    severity TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    demo INTEGER DEFAULT 0,
    read INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS actions_done (
    identity_id INTEGER NOT NULL,
    action TEXT NOT NULL,             -- e.g. 'password:Adobe', '2fa'
    PRIMARY KEY (identity_id, action)
);
-- Face Lock: one encrypted 128-number face code per identity. Never a photo.
CREATE TABLE IF NOT EXISTS face_templates (
    identity_id INTEGER PRIMARY KEY,
    emb_enc BLOB NOT NULL,
    created_at REAL NOT NULL,
    fails INTEGER DEFAULT 0
);
-- "Delete my face data": face tokens made before this time stop working.
CREATE TABLE IF NOT EXISTS face_resets (
    vh TEXT PRIMARY KEY,
    at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS face_challenges (
    id TEXT PRIMARY KEY,
    identity_id INTEGER NOT NULL,
    purpose TEXT NOT NULL,            -- 'enroll' | 'login'
    seq TEXT NOT NULL,                -- JSON list of poses, e.g. ["center","left","right"]
    expires_at REAL NOT NULL,
    used INTEGER DEFAULT 0
);
-- Audit trail: pseudonymous actor label only, never an email, phone or photo.
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at REAL NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    result TEXT NOT NULL
);
-- Last scan per identity, without the email/phone: feeds the AI Copilot and the PDF report.
CREATE TABLE IF NOT EXISTS scan_cache (
    identity_id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    data TEXT NOT NULL
);
"""


def init_db() -> None:
    config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as c:
        c.executescript(SCHEMA)
        _migrate(c)


def _migrate(c) -> None:
    """Upgrade a database made by the earlier version (plain-text emails)."""
    cols = {r["name"] for r in c.execute("PRAGMA table_info(identities)")}
    if "value_enc" not in cols:
        c.execute("ALTER TABLE identities ADD COLUMN value_enc TEXT")
    for r in c.execute("SELECT id, value FROM identities WHERE value NOT LIKE 'vh:%'").fetchall():
        c.execute("UPDATE identities SET value=?, value_enc=? WHERE id=?",
                  (crypto.blind_index(r["value"]), crypto.encrypt(r["value"]), r["id"]))
    c.execute("DELETE FROM otps WHERE identity_value NOT LIKE 'vh:%'")   # old codes: just expire them


def identity_dict(row) -> dict:
    """Row from `identities` -> dict with the email/phone decrypted into 'value'.

    Raises crypto.InvalidToken if the data key changed since it was stored."""
    d = dict(row)
    enc = d.pop("value_enc", None)
    d["value_hash"] = d["value"]
    d["value"] = crypto.decrypt(enc) if enc else ""
    return d


@contextmanager
def connect():
    conn = sqlite3.connect(config.DATABASE_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def now() -> float:
    return time.time()
