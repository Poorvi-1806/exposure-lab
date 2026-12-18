"""AI Copilot: explains the user's own scan, answers questions about it, and explains scam verdicts.

Grounding rule: the model sees a numbered list of facts (the user's breaches and attack
scenarios, their score, and the knowledge base) and must cite a fact id for every step.
Steps citing an id that wasn't given are dropped, so the AI cannot invent sources.
With no API key, a timeout or an error, the same features answer from templates.
The trained checkers always decide verdicts; the AI only explains them.
"""
from __future__ import annotations

import json
import re

from . import kb, llm

LANGS = {"en": "English", "hi": "Hindi (Devanagari script)", "kn": "Kannada (Kannada script)"}
REFUSAL = "I can only help with your exposure results and staying safe online."
_cache: dict[tuple, dict] = {}


# ------------------------------------------------------------------ facts
def facts(scan: dict | None) -> list[dict]:
    """Numbered facts the AI may use. scan = the cached scan (no email/phone inside)."""
    out = []
    if scan:
        a = scan["assessment"]
        exposed = ", ".join(f"{b['label'].lower()} {b['count']}" for b in a["breakdown"] if b["count"])
        out.append({"id": "S1", "source": "Your risk score",
                    "text": f"Score {a['score']}/100, level {a['level']}. Exposed: {exposed or 'nothing yet'}. "
                            f"{len(scan['breaches'])} breaches found ({scan['mode']} mode)."})
        for i, b in enumerate(scan["breaches"], 1):
            year = (b.get("breach_date") or "")[:4]
            pw = ""
            if b.get("weak_password_probability") is not None:
                pw = f" Model estimate that passwords were stored weakly: {b['weak_password_probability']:.2f}."
                pw += " User marked this password as changed." if b.get("password_changed") else ""
            out.append({"id": f"B{i}", "source": f"Breach: {b['title']} ({year})",
                        "text": f"{b['title']} breach ({year}) leaked: {', '.join(b['data_classes'])}.{pw}"})
        for i, t in enumerate(scan["threats"], 1):
            out.append({"id": f"T{i}", "source": f"Attacks › {t['title']}",
                        "text": f"{t['title']} ({t['level']} risk, from {', '.join(t['from'])}): {t['what']} "
                                f"Fixes: {' '.join(t['fixes'])}"})
    for d in kb.DOCS:
        out.append({"id": d["id"], "source": d["source"], "text": f"{d['title']}: {d['text']}"})
    return out


def _fact_text(fs: list[dict]) -> str:
    return "\n".join(f"[{f['id']}] {f['text']}" for f in fs)


def _system(lang: str, task: str) -> str:
    return (f"You are Exposure Lab's privacy assistant for people in India. {task} "
            "Use ONLY the numbered facts. Never invent breaches, numbers, laws, phone numbers or websites. "
            f"Write in {LANGS[lang]}, in short, plain sentences a non-technical person understands. "
            "Reply with JSON only.")


# ------------------------------------------------------------------ plan
def plan(identity_id: int, scan: dict | None, lang: str = "en") -> dict:
    if not scan:
        return {"summary": "Run a scan first.", "steps": [], "provider": "templates", "lang": "en", "status": "no scan"}
    key = (identity_id, scan["at"], lang)
    if key in _cache:
        return _cache[key]
    fs = facts(scan)
    ids = {f["id"]: f for f in fs}
    out, status = llm.complete_json(
        _system(lang, "Explain this person's data exposure and give the 3 most urgent steps."),
        _fact_text(fs) + '\n\nReturn {"summary": "max 2 sentences", "steps": [{"text": "one action", '
                         '"fact_id": "an id from the list"}]} with exactly 3 steps, most urgent first.')
    result = None
    if out and isinstance(out.get("steps"), list):
        steps = [{"text": str(s.get("text", ""))[:240], "source": ids[s["fact_id"]]["source"]}
                 for s in out["steps"] if isinstance(s, dict) and s.get("fact_id") in ids and s.get("text")][:3]
        if steps and out.get("summary"):
            result = {"summary": str(out["summary"])[:400], "steps": steps, "provider": status,
                      "lang": lang, "status": "ai"}
    if result is None:
        result = _template_plan(scan)
        result["status"] = status
        if lang != "en":
            result["note"] = "Translation needs the AI service, which isn't available right now. Showing English."
    if len(_cache) > 500:
        _cache.clear()
    _cache[key] = result
    return result


def _template_plan(scan: dict) -> dict:
    a = scan["assessment"]
    top = sorted((b for b in a["breakdown"] if b["count"]), key=lambda b: -b["count"])[:2]
    parts = [f"Your score is {a['score']} out of 100 ({a['level']})."]
    if top:
        parts.append("Most of it comes from your " + " and ".join(b["label"].lower() for b in top) + " leaking.")
    steps, seen = [], set()
    for t in scan["threats"]:
        for fix in t["fixes"]:
            if fix not in seen:
                seen.add(fix)
                steps.append({"text": fix, "source": f"Attacks › {t['title']}"})
    if not steps:
        steps = [{"text": d["text"].split(". ")[0] + ".", "source": d["source"]}
                 for d in kb.DOCS if d["id"] in ("g-otp", "g-2fa")]
    return {"summary": " ".join(parts), "steps": steps[:3], "provider": "templates", "lang": "en"}


# ------------------------------------------------------------------ ask
def ask(scan: dict | None, question: str, lang: str = "en") -> dict:
    question = question.strip()[:400]
    fs = facts(scan)
    ids = {f["id"]: f for f in fs}
    out, status = llm.complete_json(
        _system(lang, "Answer the person's question about their own exposure results or staying safe online. "
                      "If the question is about anything else, set on_topic to false."),
        _fact_text(fs) + f"\n\nQuestion: {llm.redact(question)}\n\n"
                         'Return {"on_topic": true/false, "answer": "max 90 words", "fact_ids": ["ids used"]}.')
    if out and "on_topic" in out:
        if out.get("on_topic") is False:
            return {"answer": REFUSAL, "sources": [], "fact_ids": [], "refused": True, "provider": status, "status": "ai"}
        used = [i for i in out.get("fact_ids") or [] if i in ids]
        srcs = list(dict.fromkeys(ids[i]["source"] for i in used))
        if out.get("answer") and srcs:
            return {"answer": str(out["answer"])[:900], "sources": srcs, "fact_ids": used, "refused": False,
                    "provider": status, "status": "ai"}
    res = _template_ask(scan, question)
    res["status"] = status
    if lang != "en":
        res["note"] = "Translation needs the AI service, which isn't available right now. Showing English."
    return res


_CLASS_DOC = {"Passwords": "s-takeover", "Email addresses": "s-phishing", "Phone numbers": "s-scamcalls",
              "Physical addresses": "s-doorstep", "Dates of birth": "s-identity"}
_CLASS_WORDS = {"password": "Passwords", "email": "Email addresses", "phone": "Phone numbers",
                "number": "Phone numbers", "address": "Physical addresses", "birth": "Dates of birth",
                "dob": "Dates of birth"}


def _template_ask(scan: dict | None, question: str) -> dict:
    ql = question.lower()
    toks = set(kb.tokens(question))
    breaches = (scan or {}).get("breaches", [])
    named = [b for b in breaches if b["title"].lower() in ql or (b.get("name") or "").lower() in ql]
    hits = kb.INDEX.search(question, k=2)
    on_topic = bool(toks & kb.TOPIC_WORDS)
    if not named and (not on_topic or (not hits and not scan)):
        return {"answer": REFUSAL, "sources": [], "fact_ids": [], "refused": True, "provider": "templates"}
    parts, srcs, ids = [], [], []
    yr = lambda b: (b.get("breach_date") or "")[:4]
    doc = hits[0][1] if hits else None

    if scan and toks & {"first", "priority", "start", "urgent"}:          # "what should I fix first?"
        steps = _template_plan(scan)["steps"]
        parts.append("Start with: " + steps[0]["text"] + (" Then: " + steps[1]["text"] if len(steps) > 1 else ""))
        srcs += [s["source"] for s in steps[:2]]
        ids += ["T1"] if scan["threats"] else ["S1"]
        doc = None
    elif scan and re.search(r"\b(my|me|i|am i)\b", ql):                 # about the user's own data
        words = toks - ({"address"} if "email address" in ql else set())
        classes = {c for w, c in _CLASS_WORDS.items() if w in words}
        if classes:          # follow up with the attack that this kind of data enables
            doc = next(d for d in kb.DOCS if d["id"] == _CLASS_DOC[sorted(classes)[0]])
        for c in sorted(classes):
            hit = [(i, b) for i, b in enumerate(breaches, 1) if c in b["data_classes"]]
            if hit:
                parts.append(f"{len(hit)} of your breaches leaked {c.lower()}, including " +
                             ", ".join(f"{b['title']} ({yr(b)})" for _, b in hit[:4]) + ".")
                srcs += [f"Breach: {b['title']} ({yr(b)})" for _, b in hit[:2]]
                ids += [f"B{i}" for i, _ in hit[:2]]
            else:
                parts.append(f"None of your breaches leaked {c.lower()}.")
                srcs.append("Your risk score")
                ids.append("S1")
    for i, b in enumerate(breaches, 1):
        if b in named[:1]:
            parts.append(f"The {b['title']} breach ({yr(b)}) leaked: {', '.join(b['data_classes']).lower()}.")
            srcs.append(f"Breach: {b['title']} ({yr(b)})")
            ids.append(f"B{i}")
    if doc:
        parts.append(doc["text"])
        srcs.append(doc["source"])
        ids.append(doc["id"])
    if not parts:
        return {"answer": REFUSAL, "sources": [], "fact_ids": [], "refused": True, "provider": "templates"}
    return {"answer": " ".join(parts), "sources": list(dict.fromkeys(srcs)), "fact_ids": list(dict.fromkeys(ids)),
            "refused": False, "provider": "templates"}


# ------------------------------------------------------------------ explain a scam verdict
def explain_scam(text: str, result: dict, link: dict | None = None, lang: str = "en") -> dict:
    verdict = result["verdict"]
    info = {"message": llm.redact(text[:1200]), "verdict_from_trained_model": verdict,
            "words_the_model_focused_on": [(f.get("label") or f.get("token")) if isinstance(f, dict) else f
                                           for f in result.get("focus") or []][:6],
            "warning_signs": result.get("red_flags", [])[:5],
            "link_check": {"website": link["website"], "verdict": link["verdict"]} if link else None}
    out, status = llm.complete_json(
        _system(lang, "Explain in at most 70 words why the checker gave this verdict, then give one safety action. "
                      "Do not change or question the verdict."),
        _fact_text([f for f in facts(None) if f["id"] in ("g-1930", "g-chakshu", "g-otp", "g-links")]) +
        "\n\nCheck result:\n" + json.dumps(info, ensure_ascii=False) + '\n\nReturn {"explanation": "..."}.')
    if out and out.get("explanation"):
        return {"explanation": str(out["explanation"])[:700], "provider": status, "status": "ai"}
    res = {"explanation": _template_explain(info), "provider": "templates", "status": status}
    if lang != "en":
        res["note"] = "Translation needs the AI service, which isn't available right now. Showing English."
    return res


def _template_explain(info: dict) -> str:
    v = info["verdict_from_trained_model"]
    words = [w for w in info["words_the_model_focused_on"] if isinstance(w, str) and re.search(r"\w", w)]
    parts = []
    if v in ("likely scam", "suspicious"):
        parts.append(f"The checker rated this message {v}.")
        if words:
            parts.append("It focused on " + ", ".join(f"“{w}”" for w in words[:4]) + ".")
        if info["warning_signs"]:
            parts.append("Warning signs: " + "; ".join(w.rstrip(". ") for w in info["warning_signs"][:2]) + ".")
        if info["link_check"] and info["link_check"]["verdict"] in ("likely phishing", "suspicious"):
            parts.append(f"The link goes to {info['link_check']['website']}, rated {info['link_check']['verdict']}.")
        parts.append("Don't reply, tap links or share an OTP. Report it on Sanchar Saathi (Chakshu); "
                     "if you lost money, call 1930.")
    else:
        parts.append("The checker found no strong scam signs.")
        parts.append("Still, never share an OTP, PIN or card number, whoever asks.")
    return " ".join(parts)
