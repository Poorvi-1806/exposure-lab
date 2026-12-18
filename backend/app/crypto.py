"""Encryption at rest and blind indexes.

* Emails, phone numbers and face codes are stored encrypted with Fernet
  (AES-128-CBC + HMAC-SHA256, from the `cryptography` library).
* Lookups use a "blind index": a keyed HMAC of the value, so the database can
  find a row without ever holding the plain value.

Both keys are derived from DATA_KEY (falls back to SECRET_KEY) with HKDF, so a
leaked database file alone reveals neither emails, phone numbers nor faces.
"""
from __future__ import annotations

import base64
import hashlib
import hmac

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import config

__all__ = ["encrypt", "decrypt", "encrypt_bytes", "decrypt_bytes", "blind_index", "actor_label", "InvalidToken"]


def _derive(info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"exposure-lab/v1",
                info=info).derive(config.DATA_KEY.encode())


_fernet = Fernet(base64.urlsafe_b64encode(_derive(b"fernet")))
_bidx_key = _derive(b"blind-index")


def encrypt(text: str) -> str:
    return _fernet.encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    return _fernet.decrypt(token.encode()).decode()


def encrypt_bytes(data: bytes) -> bytes:
    return _fernet.encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    return _fernet.decrypt(token)


def blind_index(value: str) -> str:
    """Stable, keyed, one-way lookup key for an email or phone number."""
    return "vh:" + hmac.new(_bidx_key, value.encode(), hashlib.sha256).hexdigest()


def actor_label(index: str) -> str:
    """Short pseudonymous label for the audit log, e.g. 'u_7f3a…c1'. Never the email."""
    h = index[3:] if index.startswith("vh:") else hashlib.sha256(index.encode()).hexdigest()
    return f"u_{h[:4]}…{h[-2:]}"
