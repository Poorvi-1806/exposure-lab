"""SQLite storage (stdlib only). One file, created on first start."""
import sqlite3
import time
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS identities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,               -- 'email' | 'phone'
    value TEXT NOT NULL UNIQUE,
    verified_at REAL,
    monitor INTEGER DEFAULT 0,
    demo INTEGER DEFAULT 1,
    last_scan_at REAL,
    known_breaches TEXT DEFAULT '[]'  -- JSON list of breach names seen so far
);
CREATE TABLE IF NOT EXISTS otps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    identity_value TEXT NOT NULL,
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
"""


def init_db() -> None:
    config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as c:
        c.executescript(SCHEMA)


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
