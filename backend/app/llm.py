"""LLM connectors (Gemini or Groq, both have free tiers) with privacy and failure handling.

* Every prompt passes through `redact` first: emails, phone numbers, Aadhaar-style and PAN
  numbers are replaced with placeholders, so they never leave the server.
* Calls time out (LLM_TIMEOUT_SECONDS) and any failure returns None, so callers fall back
  to built-in templates instead of breaking.
"""
from __future__ import annotations

import json
import logging
import re

import httpx

from . import config

log = logging.getLogger("llm")

_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_AADHAAR = re.compile(r"(?<!\d)[2-9]\d{3}[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)")
_PAN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
_PHONE = re.compile(r"(?<![\w])(?:\+?\d[\d\s\-()]{7,16}\d)(?![\w])")


def redact(text: str) -> str:
    text = _EMAIL.sub("[EMAIL]", text)
    text = _AADHAAR.sub("[ID NUMBER]", text)
    text = _PAN.sub("[ID NUMBER]", text)
    return _PHONE.sub(lambda m: "[PHONE]" if sum(ch.isdigit() for ch in m.group()) >= 8 else m.group(), text)


def _parse_json(text: str) -> dict | None:
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        out = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            return None
        try:
            out = json.loads(m.group())
        except json.JSONDecodeError:
            return None
    return out if isinstance(out, dict) else None


def _gemini(system: str, user: str, model: str) -> httpx.Response:
    return httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": config.GEMINI_API_KEY, "Content-Type": "application/json"},
        json={"systemInstruction": {"parts": [{"text": system}]},
              "contents": [{"role": "user", "parts": [{"text": user}]}],
              "generationConfig": {"temperature": 0.3, "maxOutputTokens": 2048,
                                   "responseMimeType": "application/json"}},
        timeout=config.LLM_TIMEOUT_SECONDS)


def _call_gemini(system: str, user: str) -> str:
    r = _gemini(system, user, config.GEMINI_MODEL)
    if r.status_code == 404:           # model retired: use Google's moving alias instead
        r = _gemini(system, user, "gemini-flash-lite-latest")
    r.raise_for_status()
    parts = r.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


def _call_groq(system: str, user: str) -> str:
    r = httpx.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
        json={"model": config.GROQ_MODEL, "temperature": 0.3,
              "response_format": {"type": "json_object"},
              "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
        timeout=config.LLM_TIMEOUT_SECONDS)
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def complete_json(system: str, user: str) -> tuple[dict | None, str]:
    """Returns (parsed JSON or None, status). status: 'gemini' | 'groq' | 'no key' | 'timeout' | 'error'."""
    provider = config.llm_provider()
    if provider == "templates":
        return None, "no key"
    user = redact(user)                 # defence in depth: callers redact too
    try:
        raw = _call_gemini(system, user) if provider == "gemini" else _call_groq(system, user)
    except httpx.TimeoutException:
        log.warning("%s timed out", provider)
        return None, "timeout"
    except Exception as exc:            # 401/429/5xx/bad shape: never break the page
        log.warning("%s failed: %s", provider, type(exc).__name__)
        return None, "error"
    out = _parse_json(raw)
    return (out, provider) if out is not None else (None, "error")
