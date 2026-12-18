"""Ownership verification: 6-digit OTP + magic link, then a session token."""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import smtplib
from email.message import EmailMessage

from fastapi import Header, HTTPException

from . import config, crypto
from .db import connect, identity_dict, now

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?[0-9]{8,15}$")


def _h(value: str) -> str:
    return hmac.new(config.SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()


def normalise(kind: str, value: str) -> str:
    value = value.strip()
    if kind == "email":
        value = value.lower()
        if not EMAIL_RE.match(value):
            raise HTTPException(422, "That doesn't look like an email address.")
    elif kind == "phone":
        value = re.sub(r"[\s\-()]", "", value)
        if not PHONE_RE.match(value):
            raise HTTPException(422, "Enter the phone number with country code, e.g. +91 98765 43210.")
    else:
        raise HTTPException(422, "kind must be 'email' or 'phone'")
    return value


def _send_email(to: str, code: str, link: str) -> None:
    msg = EmailMessage()
    msg["Subject"] = f"Your {config.APP_NAME} code: {code}"
    msg["From"] = config.SMTP_FROM
    msg["To"] = to
    msg.set_content(
        f"Your verification code is {code}\n\n"
        f"Or open this link to confirm it's you:\n{link}\n\n"
        "The code expires in 10 minutes. If you didn't ask for this, ignore this email."
    )
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as s:
        s.starttls()
        s.login(config.SMTP_USER, config.SMTP_PASSWORD)
        s.send_message(msg)


def request_otp(kind: str, raw_value: str) -> dict:
    value = normalise(kind, raw_value)
    vh = crypto.blind_index(value)          # the database only ever sees this hash + the encrypted value
    with connect() as c:
        recent = c.execute(
            "SELECT COUNT(*) FROM otps WHERE identity_value=? AND created_at>?",
            (vh, now() - 600)).fetchone()[0]
        if recent >= config.OTP_MAX_REQUESTS_PER_10_MIN:
            raise HTTPException(429, "Too many codes requested. Try again in 10 minutes.")
        code = f"{secrets.randbelow(10**6):06d}"
        magic = secrets.token_urlsafe(24)
        c.execute("UPDATE otps SET used=1 WHERE identity_value=? AND used=0", (vh,))
        c.execute(
            "INSERT INTO otps(identity_value,code_hash,magic_hash,expires_at,created_at) VALUES(?,?,?,?,?)",
            (vh, _h(code), _h(magic), now() + config.OTP_TTL_SECONDS, now()))
        c.execute("INSERT OR IGNORE INTO identities(kind,value,value_enc) VALUES(?,?,?)",
                  (kind, vh, crypto.encrypt(value)))
        # refresh the encrypted copy (also repairs it if the data key was rotated)
        c.execute("UPDATE identities SET value_enc=? WHERE value=?", (crypto.encrypt(value), vh))

    link = f"{config.PUBLIC_BASE_URL}/?magic={magic}&id={value}"
    resp = {"sent_to": value, "kind": kind, "expires_in": config.OTP_TTL_SECONDS}
    if kind == "email" and not config.DEMO_OTP:
        try:
            _send_email(value, code, link)
            resp["delivery"] = "email"
            return resp
        except Exception as exc:  # surface a clean error, never the code
            raise HTTPException(502, f"Couldn't send the email ({type(exc).__name__}). Check SMTP settings.")
    # Demo delivery: no SMS provider configured / SMTP off. Labelled in the UI.
    resp.update({"delivery": "demo", "demo_code": code, "demo_magic": magic,
                 "note": "Demo mode: no email/SMS was sent. The code is shown on screen."})
    return resp


def issue_session(c, identity_id: int) -> dict:
    ident = identity_dict(c.execute("SELECT * FROM identities WHERE id=?", (identity_id,)).fetchone())
    c.execute("UPDATE identities SET verified_at=? WHERE id=?", (now(), identity_id))
    token = secrets.token_urlsafe(32)
    c.execute("INSERT INTO sessions(token_hash,identity_id,expires_at) VALUES(?,?,?)",
              (_h(token), identity_id, now() + config.SESSION_TTL_HOURS * 3600))
    return {"token": token, "identity": {"kind": ident["kind"], "value": ident["value"]}}


def find_identity(kind: str, raw_value: str) -> dict | None:
    """Look up a (verified) identity by email/phone via its blind index."""
    vh = crypto.blind_index(normalise(kind, raw_value))
    with connect() as c:
        row = c.execute("SELECT * FROM identities WHERE value=? AND verified_at IS NOT NULL", (vh,)).fetchone()
    return identity_dict(row) if row else None


def verify(value_raw: str, kind: str, code: str | None = None, magic: str | None = None) -> dict:
    vh = crypto.blind_index(normalise(kind, value_raw))
    with connect() as c:
        otp = c.execute(
            "SELECT * FROM otps WHERE identity_value=? AND used=0 ORDER BY id DESC LIMIT 1",
            (vh,)).fetchone()
        if not otp or otp["expires_at"] < now():
            raise HTTPException(400, "This code has expired. Ask for a new one.")
        if otp["attempts"] >= config.OTP_MAX_ATTEMPTS:
            raise HTTPException(429, "Too many wrong attempts. Ask for a new code.")
        ok = (code and hmac.compare_digest(_h(code.strip()), otp["code_hash"])) or \
             (magic and hmac.compare_digest(_h(magic), otp["magic_hash"]))
        if not ok:
            c.execute("UPDATE otps SET attempts=attempts+1 WHERE id=?", (otp["id"],))
            raise HTTPException(400, "That code isn't right.")
        c.execute("UPDATE otps SET used=1 WHERE id=?", (otp["id"],))
        ident_id = c.execute("SELECT id FROM identities WHERE value=?", (vh,)).fetchone()["id"]
        c.execute("UPDATE face_templates SET fails=0 WHERE identity_id=?", (ident_id,))  # a code unlocks Face Lock again
        return issue_session(c, ident_id)


def identity_from_token(token: str) -> dict:
    if not token:
        raise HTTPException(401, "Please verify your email or phone first.")
    with connect() as c:
        row = c.execute(
            "SELECT i.* FROM sessions s JOIN identities i ON i.id=s.identity_id "
            "WHERE s.token_hash=? AND s.expires_at>?", (_h(token), now())).fetchone()
    if not row:
        raise HTTPException(401, "Your session expired. Please verify again.")
    try:
        return identity_dict(row)
    except crypto.InvalidToken:      # data key changed since this was stored
        raise HTTPException(401, "Please verify again.")


def current_identity(authorization: str = Header(default="")):
    """FastAPI dependency: resolves 'Bearer <token>' to a verified identity (email/phone decrypted)."""
    return identity_from_token(authorization.removeprefix("Bearer ").strip())


def is_admin(ident: dict) -> bool:
    if config.ADMIN_EMAILS:
        return ident["kind"] == "email" and ident["value"].lower() in config.ADMIN_EMAILS
    return config.DEMO_OTP          # open demo: no admin list set and no real email delivery
