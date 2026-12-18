"""Exposure Lab API.  Run:  uvicorn app.main:app --reload  (from backend/)"""
from __future__ import annotations

import asyncio
import base64
import json
import random
import re
import secrets
from contextlib import asynccontextmanager
from typing import Literal

import numpy as np
from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import (audit, auth, config, copilot, crypto, deletion, face, hub, idcard, monitor, phishing, photo,
               report, risk, sms, sources)
from .db import connect, identity_dict, init_db, now


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    risk.model_bundle()          # fail fast if the model file is missing
    hub.bind_loop(asyncio.get_running_loop())   # live alerts are sent from this loop
    monitor.start()
    yield
    monitor.stop()


app = FastAPI(title="Exposure Lab API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS,
                   allow_methods=["*"], allow_headers=["*"])


# ------------------------------------------------------------------ schemas
class OtpRequest(BaseModel):
    kind: Literal["email", "phone"]
    value: str = Field(min_length=3, max_length=254)


class OtpVerify(BaseModel):
    kind: Literal["email", "phone"]
    value: str
    code: str | None = None
    magic: str | None = None


class ScanRequest(BaseModel):
    demo: bool = True


class BrokerUpdate(BaseModel):
    broker: str
    status: Literal["found", "clear", "removed", "unchecked"]


class AppIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    connected_on: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    data_shared: list[str] = []


class ActionIn(BaseModel):
    action: str = Field(max_length=120)   # 'password:<BreachName>' | '2fa'
    done: bool = True


class DeletionIn(BaseModel):
    company: str = Field(min_length=1, max_length=120)
    jurisdiction: Literal["in"] = "in"
    context: str = Field(default="", max_length=400)
    full_name: str = Field(default="", max_length=120)


class MonitorIn(BaseModel):
    enabled: bool


class LinkIn(BaseModel):
    url: str = Field(min_length=3, max_length=2000)


class MessageIn(BaseModel):
    text: str = Field(min_length=2, max_length=2000)


Lang = Literal["en", "hi", "kn"]


class AiPlanIn(BaseModel):
    lang: Lang = "en"


class AiAskIn(BaseModel):
    question: str = Field(min_length=2, max_length=400)
    lang: Lang = "en"


class ExplainIn(BaseModel):
    text: str = Field(min_length=2, max_length=2000)
    lang: Lang = "en"


class ImageIn(BaseModel):
    image: str = Field(min_length=20, max_length=6_000_000)   # base64 / data: URL, about 4 MB of picture
    lang: Lang = "en"


class FaceChallengeIn(BaseModel):
    purpose: Literal["enroll", "login"]
    kind: Literal["email", "phone"] | None = None
    value: str | None = Field(default=None, max_length=254)
    face_token: str | None = Field(default=None, max_length=8000)


class FaceFramesIn(BaseModel):
    challenge_id: str = Field(min_length=10, max_length=64)
    frames: list[str] = Field(min_length=3, max_length=3)
    consent: bool = False


# ------------------------------------------------------------------ public
@app.get("/api/health")
def health():
    return {"ok": True, "breaches_in_catalogue": len(sources.catalogue())}


@app.get("/api/config")
def get_config():
    return {**config.capabilities(), "face_lock": face.available(), "attribution": {
        "text": "Breach data from Have I Been Pwned", "url": "https://haveibeenpwned.com",
        "license": "CC BY 4.0"}}


@app.get("/api/model")
def model_card():
    m = json.loads(config.METRICS_PATH.read_text())
    keep = ["task", "dataset", "preprocessing", "split", "selected_model", "test_metrics",
            "repeated_cv_5x5_trainval", "baselines_test", "permutation_importance_val",
            "leakage_audit", "target_90pct_met"]
    out = {k: m[k] for k in keep if k in m}
    for key, path in (("phishing", phishing.PHISHING_METRICS_PATH), ("sms", sms.SMS_METRICS_PATH)):
        if path.exists():
            x = json.loads(path.read_text())
            out[key] = {k: x.get(k) for k in ("task", "dataset", "preprocessing", "selected_model", "test_metrics",
                                              "test_accuracy_95ci", "repeated_cv_5x3_trainval", "baselines_test",
                                              "target_90pct_met")}
    deep = {}
    for key, name in (("sms", "sms_dl_metrics.json"), ("phishing", "phishing_dl_metrics.json"), ("breach", "breach_dl_metrics.json")):
        f = config.BASE_DIR / "ml" / "artifacts" / name
        if f.exists():
            x = json.loads(f.read_text())
            deep[key] = {"selected": x["selected_model"],
                         "candidates": [{"name": k, "validation": v["accuracy"],
                                         "test": x["test_all_candidates"][k]["accuracy"]} for k, v in x["validation"].items()]}
    out["deep"] = deep
    return out


@app.post("/api/auth/request")
def otp_request(body: OtpRequest):
    return auth.request_otp(body.kind, body.value)


@app.post("/api/auth/verify")
def otp_verify(body: OtpVerify):
    if not body.code and not body.magic:
        raise HTTPException(422, "Enter the code from your message.")
    return auth.verify(body.value, body.kind, code=body.code, magic=body.magic)


# ------------------------------------------------------------------ verified
def _done(identity_id: int) -> set[str]:
    with connect() as c:
        return {r["action"] for r in c.execute("SELECT action FROM actions_done WHERE identity_id=?", (identity_id,))}


@app.post("/api/scan")
def scan(body: ScanRequest, ident: dict = Depends(auth.current_identity)):
    with connect() as c:
        c.execute("UPDATE identities SET demo=? WHERE id=?", (int(body.demo), ident["id"]))
    ident["demo"] = int(body.demo)
    breaches = sources.scan_breaches(ident, body.demo, extra_demo=_extra_demo(ident["id"]))
    public = sources.scan_public_web(ident, body.demo)
    apps = sources.scan_apps(ident, body.demo)
    assessment = risk.assess(breaches["items"], public, apps["items"], _done(ident["id"]))
    if breaches["status"] != "ok":
        assessment["incomplete"] = True
        assessment["summary"] = ("This score is incomplete: the breach check couldn't run (" + breaches["note"] +
                                 ") Only public-web and app findings are counted.")
    monitor.check_identity({**ident, "known_breaches": _known(ident["id"])}, result=breaches)
    threats = risk.threats(breaches["items"])
    mode = "demo" if body.demo else "live"
    _cache_scan(ident["id"], mode, assessment, threats)
    audit.log(ident, "Scan", f"{mode}: {len(breaches['items'])} breaches, score {assessment['score']}")
    return {
        "identity": {"kind": ident["kind"], "value": ident["value"]},
        "mode": "demo" if body.demo else "live",
        "sources": {
            "breaches": {k: v for k, v in breaches.items() if k != "items"} | {"count": len(breaches["items"])},
            "public_web": public,
            "apps": apps,
        },
        "assessment": assessment,
        "timeline": risk.timeline(breaches["items"], apps["items"]),
        "threats": threats,
    }


def _cache_scan(identity_id: int, mode: str, a: dict, threats: list[dict]) -> None:
    """Keep the last scan without the email/phone, for the AI Copilot and the PDF report."""
    data = {
        "at": now(), "mode": mode,
        "assessment": {"score": a["score"], "level": a["level"], "summary": a["summary"],
                       "breakdown": a["breakdown"], "incomplete": bool(a.get("incomplete")),
                       "two_factor_enabled": bool(a.get("two_factor_enabled"))},
        "breaches": [{k: b.get(k) for k in ("name", "title", "domain", "breach_date", "data_classes",
                                            "weak_password_probability", "password_changed")}
                     for b in a["breaches"]],
        "threats": [{"title": t["title"], "what": t["what"], "level": t["level"], "from": t["from"],
                     "fixes": [f["text"] for f in t["fixes"]]} for t in threats],
    }
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO scan_cache(identity_id,at,data) VALUES(?,?,?)",
                  (identity_id, data["at"], json.dumps(data)))


def _scan_cache(identity_id: int) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT data FROM scan_cache WHERE identity_id=?", (identity_id,)).fetchone()
    return json.loads(r["data"]) if r else None


def _known(identity_id: int) -> str:
    with connect() as c:
        return c.execute("SELECT known_breaches FROM identities WHERE id=?", (identity_id,)).fetchone()[0]


def _extra_demo(identity_id: int) -> list[str]:
    with connect() as c:
        return [r["action"].split(":", 1)[1] for r in c.execute(
            "SELECT action FROM actions_done WHERE identity_id=? AND action LIKE 'demo_extra:%'", (identity_id,))]


@app.post("/api/public-web/broker")
def update_broker(body: BrokerUpdate, ident: dict = Depends(auth.current_identity)):
    try:
        sources.set_broker_status(ident["id"], body.broker, body.status)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return {"ok": True}


@app.post("/api/apps")
def create_app(body: AppIn, ident: dict = Depends(auth.current_identity)):
    sources.add_app(ident["id"], body.name, body.connected_on, body.data_shared)
    return {"ok": True}


@app.delete("/api/apps/{app_id}")
def remove_app(app_id: int, ident: dict = Depends(auth.current_identity)):
    sources.delete_app(ident["id"], app_id)
    return {"ok": True}


@app.post("/api/actions")
def mark_action(body: ActionIn, ident: dict = Depends(auth.current_identity)):
    if body.action.startswith("demo_extra:"):
        raise HTTPException(422, "reserved action")
    with connect() as c:
        if body.done:
            c.execute("INSERT OR IGNORE INTO actions_done VALUES(?,?)", (ident["id"], body.action))
        else:
            c.execute("DELETE FROM actions_done WHERE identity_id=? AND action=?", (ident["id"], body.action))
    return {"ok": True}


@app.post("/api/actions/deletion-request")
def deletion_request(body: DeletionIn, ident: dict = Depends(auth.current_identity)):
    audit.log(ident, "Deletion letter drafted", "DPDP s.12")
    return deletion.draft(body.company, ident["value"], body.jurisdiction, body.context, body.full_name)


@app.post("/api/monitoring")
def set_monitoring(body: MonitorIn, ident: dict = Depends(auth.current_identity)):
    with connect() as c:
        c.execute("UPDATE identities SET monitor=? WHERE id=?", (int(body.enabled), ident["id"]))
    return {"enabled": body.enabled, "interval_minutes": config.MONITOR_INTERVAL_MINUTES,
            "next_run": monitor.next_run_iso()}


@app.post("/api/monitoring/run-now")
def run_now(ident: dict = Depends(auth.current_identity)):
    with connect() as c:
        row = identity_dict(c.execute("SELECT * FROM identities WHERE id=?", (ident["id"],)).fetchone())
    new = monitor.check_identity(row, extra_demo=_extra_demo(ident["id"]))
    audit.log(ident, "Monitor check", f"{new} new")
    return {"new_exposures": new}


@app.post("/api/monitoring/simulate")
def simulate_new_exposure(ident: dict = Depends(auth.current_identity)):
    """Demo only: add one more real catalogue breach to this identity's sample set,
    then run the monitor so the alert pipeline can be seen end to end."""
    with connect() as c:
        row = identity_dict(c.execute("SELECT * FROM identities WHERE id=?", (ident["id"],)).fetchone())
    if not row["demo"]:
        raise HTTPException(400, "Simulation is only available with demo data switched on.")
    current = {b["Name"] for b in sources.scan_breaches(row, True, _extra_demo(ident["id"]))["items"]}
    candidates = sorted((b for b in sources.catalogue().values()
                         if b["Name"] not in current and b.get("IsVerified") and not b.get("IsSensitive")
                         and sources.is_indian(b)),
                        key=lambda b: b.get("AddedDate", ""), reverse=True)
    if not candidates:
        raise HTTPException(409, "No more sample breaches available.")
    pick = candidates[0]["Name"]
    with connect() as c:
        c.execute("INSERT OR IGNORE INTO actions_done VALUES(?,?)", (ident["id"], f"demo_extra:{pick}"))
    new = monitor.check_identity(row, extra_demo=_extra_demo(ident["id"]))
    return {"added": pick, "new_exposures": new}


@app.get("/api/alerts")
def list_alerts(ident: dict = Depends(auth.current_identity)):
    with connect() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT id,created_at,severity,title,body,demo,read FROM alerts WHERE identity_id=? ORDER BY id DESC LIMIT 50",
            (ident["id"],))]
        mon = c.execute("SELECT monitor,last_scan_at FROM identities WHERE id=?", (ident["id"],)).fetchone()
    return {"alerts": rows, "unread": sum(1 for r in rows if not r["read"]),
            "monitoring": bool(mon["monitor"]), "last_scan_at": mon["last_scan_at"],
            "next_run": monitor.next_run_iso()}


@app.post("/api/alerts/read")
def read_alerts(ident: dict = Depends(auth.current_identity)):
    with connect() as c:
        c.execute("UPDATE alerts SET read=1 WHERE identity_id=?", (ident["id"],))
    return {"ok": True}


@app.post("/api/tools/check-link")
def check_link(body: LinkIn, ident: dict = Depends(auth.current_identity)):
    if not phishing.available():
        raise HTTPException(503, "The link checker isn't trained yet. Run: python -m ml.train_phishing")
    r = phishing.check(body.url)
    audit.log(ident, "Link check", r["verdict"])
    return r


@app.post("/api/tools/check-message")
def check_message(body: MessageIn, ident: dict = Depends(auth.current_identity)):
    if not sms.available():
        raise HTTPException(503, "The message checker isn't trained yet. Run: python -m ml.train_sms")
    r = sms.check(body.text)
    audit.log(ident, "Scam check", r["verdict"])
    return r


# ------------------------------------------------------------------ who am I (role, Face Lock)
def _face_row(identity_id: int):
    with connect() as c:
        return c.execute("SELECT * FROM face_templates WHERE identity_id=?", (identity_id,)).fetchone()


@app.get("/api/me")
def me(ident: dict = Depends(auth.current_identity)):
    f = _face_row(ident["id"])
    return {"identity": {"kind": ident["kind"], "value": ident["value"]},
            "face": {"available": face.available(), "enrolled": bool(f),
                     "locked": bool(f and f["fails"] >= config.FACE_MAX_FAILS)},
            "ai_provider": config.llm_provider()}


# ------------------------------------------------------------------ AI Copilot
def _ai_audit(ident: dict, what: str, res: dict) -> None:
    how = f"AI ({res['provider']})" if res.get("status") == "ai" else f"templates ({res.get('status', 'no key')})"
    audit.log(ident, f"AI {what}", how)


@app.post("/api/ai/plan")
def ai_plan(body: AiPlanIn, ident: dict = Depends(auth.current_identity)):
    res = copilot.plan(ident["id"], _scan_cache(ident["id"]), body.lang)
    _ai_audit(ident, "plan", res)
    return res


@app.post("/api/ai/ask")
def ai_ask(body: AiAskIn, ident: dict = Depends(auth.current_identity)):
    res = copilot.ask(_scan_cache(ident["id"]), body.question, body.lang)
    _ai_audit(ident, "question", res)
    return res


@app.post("/api/ai/explain")
def ai_explain(body: ExplainIn, ident: dict = Depends(auth.current_identity)):
    if not sms.available():
        raise HTTPException(503, "The message checker isn't trained yet. Run: python -m ml.train_sms")
    result = sms.check(body.text)
    link = _first_link(body.text)
    res = copilot.explain_scam(body.text, result, link, body.lang)
    _ai_audit(ident, "scam explanation", res)
    return {**res, "verdict": result["verdict"]}


_URL = re.compile(r"(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s]*)?", 2)


def _first_link(text: str) -> dict | None:
    m = _URL.search(text)
    if not m or not phishing.available() or "@" in text[max(m.start() - 1, 0):m.start()]:
        return None
    return phishing.check(m.group())


# ------------------------------------------------------------------ image tools
def _image_bytes(data: str) -> bytes:
    try:
        return base64.b64decode(data.split(",", 1)[-1] if data.startswith("data:") else data)
    except Exception:
        raise HTTPException(422, "That picture couldn't be read.")


@app.post("/api/tools/check-screenshot")
def check_screenshot(body: ImageIn, ident: dict = Depends(auth.current_identity)):
    """Screenshot of a WhatsApp/SMS -> read the text (OCR) -> the same trained checkers."""
    if not sms.available():
        raise HTTPException(503, "The message checker isn't trained yet. Run: python -m ml.train_sms")
    if not photo.ocr_available():
        raise HTTPException(503, "Reading text from pictures needs Tesseract OCR on the server.")
    try:
        text = photo.screenshot_text(_image_bytes(body.image))
    except face.FaceError as e:
        raise HTTPException(422, str(e))
    words = len(re.findall(r"[A-Za-z]{2,}", text))
    if words < 5:
        audit.log(ident, "Screenshot check", "unreadable")
        return {"readable": False, "text": text, "words": words,
                "message": f"Couldn't read enough text (only {words} words). Try a sharper screenshot, "
                           "or paste the text instead."}
    result = sms.check(text[:2000])
    link = _first_link(text)
    audit.log(ident, "Screenshot check", result["verdict"])
    return {"readable": True, "text": text[:2000], "words": words, "result": result, "link": link}


@app.post("/api/tools/check-photo")
def check_photo(body: ImageIn, ident: dict = Depends(auth.current_identity)):
    try:
        res = photo.analyse_photo(_image_bytes(body.image))
    except face.FaceError as e:
        raise HTTPException(422, str(e))
    audit.log(ident, "Photo check", f"{len(res['findings'])} problems found, photo deleted")
    return res


# ------------------------------------------------------------------ Face Lock
# The face code is kept in two places: the server database, and a "face token" in the user's own
# browser. The token is the face code encrypted and signed with the server's secret key (Fernet), so
# the browser can't read or change it. On the free plan the database is wiped on every restart; the
# token lets Face Lock keep working after that, on the browser where it was set up.
def _face_token(ident: dict, emb) -> str:
    return crypto.encrypt(json.dumps({"v": 1, "vh": ident["value_hash"], "iat": now(),
                                      "emb": [round(float(x), 6) for x in emb]}))


def _token_embedding(token: str | None, vh: str):
    if not token:
        return None
    try:
        d = json.loads(crypto.decrypt(token))
    except (crypto.InvalidToken, ValueError):
        return None
    if d.get("v") != 1 or d.get("vh") != vh or len(d.get("emb", [])) != 128:
        return None
    with connect() as c:          # turned off ("Delete my face data") after this token was made?
        r = c.execute("SELECT at FROM face_resets WHERE vh=?", (vh,)).fetchone()
    if r and d.get("iat", 0) <= r["at"]:
        return None
    return np.array(d["emb"], np.float32)


def _new_challenge(identity_id: int, purpose: str) -> dict:
    turns = ["left", "right"]
    random.shuffle(turns)
    seq = ["center", *turns]
    cid = secrets.token_urlsafe(18)
    with connect() as c:
        c.execute("DELETE FROM face_challenges WHERE expires_at<?", (now() - 600,))
        recent = c.execute("SELECT COUNT(*) FROM face_challenges WHERE identity_id=? AND expires_at>?",
                           (identity_id, now() + 120 - 600)).fetchone()[0]
        if identity_id and recent >= 15:
            raise HTTPException(429, "Too many Face Lock attempts. Wait 10 minutes or use an email code.")
        c.execute("INSERT INTO face_challenges(id,identity_id,purpose,seq,expires_at) VALUES(?,?,?,?,?)",
                  (cid, identity_id, purpose, json.dumps(seq), now() + 120))
    return {"challenge_id": cid, "sequence": seq, "expires_in": 120}


def _take_challenge(cid: str, purpose: str) -> tuple[int, list[str]]:
    with connect() as c:
        ch = c.execute("SELECT * FROM face_challenges WHERE id=? AND purpose=?", (cid, purpose)).fetchone()
        if not ch or ch["used"] or ch["expires_at"] < now():
            raise HTTPException(400, {"code": "expired", "message": "This check has expired. Please start again."})
        c.execute("UPDATE face_challenges SET used=1 WHERE id=?", (cid,))
    return ch["identity_id"], json.loads(ch["seq"])


@app.post("/api/face/challenge")
def face_challenge(body: FaceChallengeIn, authorization: str = Header(default="")):
    if not face.available():
        raise HTTPException(503, "Face Lock isn't installed on this server.")
    if body.purpose == "enroll":
        ident = auth.current_identity(authorization)
        return _new_challenge(ident["id"], "enroll")
    if not body.kind or not body.value:
        raise HTTPException(422, "Enter your email first.")
    value = auth.normalise(body.kind, body.value)
    vh = crypto.blind_index(value)
    token_emb = _token_embedding(body.face_token, vh)
    with connect() as c:
        row = c.execute("SELECT id FROM identities WHERE value=?", (vh,)).fetchone()
        if token_emb is not None and not row:          # server was restarted: bring the identity back
            c.execute("INSERT OR IGNORE INTO identities(kind,value,value_enc) VALUES(?,?,?)",
                      (body.kind, vh, crypto.encrypt(value)))
            row = c.execute("SELECT id FROM identities WHERE value=?", (vh,)).fetchone()
        target = 0
        if row:
            f = c.execute("SELECT fails FROM face_templates WHERE identity_id=?", (row["id"],)).fetchone()
            if f is None and token_emb is not None:     # ...and its saved face code
                c.execute("INSERT INTO face_templates(identity_id,emb_enc,created_at,fails) VALUES(?,?,?,0)",
                          (row["id"], crypto.encrypt_bytes(face.pack(token_emb)), now()))
                f = {"fails": 0}
            if f is not None:
                if f["fails"] >= config.FACE_MAX_FAILS:
                    raise HTTPException(429, {"code": "locked", "message":
                                              "Face Lock is locked after 3 misses. Sign in with an email code to unlock it."})
                target = row["id"]
    # Unknown email or no Face Lock: same kind of answer as a real one, so accounts can't be guessed.
    return _new_challenge(target, "login")


@app.post("/api/face/enroll")
def face_enroll(body: FaceFramesIn, ident: dict = Depends(auth.current_identity)):
    if not body.consent:
        raise HTTPException(422, "Please tick the consent box first.")
    owner, seq = _take_challenge(body.challenge_id, "enroll")
    if owner != ident["id"]:
        raise HTTPException(400, {"code": "expired", "message": "This check has expired. Please start again."})
    try:
        emb = face.check_attempt(body.frames, seq)
    except face.FaceError as e:
        audit.log(ident, "Face Lock set up", f"retry needed ({e.code})")
        raise HTTPException(422, {"code": e.code, "message": str(e)})
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO face_templates(identity_id,emb_enc,created_at,fails) VALUES(?,?,?,0)",
                  (ident["id"], crypto.encrypt_bytes(face.pack(emb)), now()))
    audit.log(ident, "Face Lock set up (consent given)", "face code saved, encrypted")
    return {"enrolled": True, "face_token": _face_token(ident, emb)}


@app.post("/api/face/login")
def face_login(body: FaceFramesIn):
    owner, seq = _take_challenge(body.challenge_id, "login")
    if not owner:
        audit.log_actor("anonymous", "Face Lock sign-in", "refused (not set up)")
        raise HTTPException(400, {"code": "not_set_up", "message":
                                  "Face Lock isn't set up for this email on this browser. "
                                  "Sign in with an email code, then choose Set up Face Lock."})
    with connect() as c:
        ident = identity_dict(c.execute("SELECT * FROM identities WHERE id=?", (owner,)).fetchone())
    f = _face_row(owner)
    if not f or f["fails"] >= config.FACE_MAX_FAILS:
        raise HTTPException(429, {"code": "locked", "message": "Face Lock is locked after 3 misses. Sign in with an email code to unlock it."})
    try:
        emb = face.check_attempt(body.frames, seq)
    except face.FaceError as e:
        counted = e.code in ("no_turn", "switch")          # light/blur problems don't count as a failed try
        if counted:
            with connect() as c:
                c.execute("UPDATE face_templates SET fails=fails+1 WHERE identity_id=?", (owner,))
        audit.log(ident, "Face Lock sign-in", f"retry ({e.code})")
        raise HTTPException(422, {"code": e.code, "message": str(e), "counted": counted})
    score = face.cosine(emb, face.unpack(crypto.decrypt_bytes(f["emb_enc"])))
    if score < config.FACE_THRESHOLD:
        with connect() as c:
            c.execute("UPDATE face_templates SET fails=fails+1 WHERE identity_id=?", (owner,))
            left = config.FACE_MAX_FAILS - c.execute("SELECT fails FROM face_templates WHERE identity_id=?",
                                                     (owner,)).fetchone()[0]
        audit.log(ident, "Face Lock sign-in", f"no match (try {config.FACE_MAX_FAILS - left} of {config.FACE_MAX_FAILS})")
        raise HTTPException(400, {"code": "no_match", "tries_left": max(left, 0), "message":
                                  "That face didn't match. Look straight at the camera in good light and try again, "
                                  "or use an email code."})
    with connect() as c:
        c.execute("UPDATE face_templates SET fails=0 WHERE identity_id=?", (owner,))
        sess = auth.issue_session(c, owner)
    audit.log(ident, "Face Lock sign-in", "matched")
    return {**sess, "score": round(score, 2), "threshold": config.FACE_THRESHOLD}


@app.delete("/api/face")
def face_delete(ident: dict = Depends(auth.current_identity)):
    with connect() as c:
        n = c.execute("DELETE FROM face_templates WHERE identity_id=?", (ident["id"],)).rowcount
        c.execute("INSERT OR REPLACE INTO face_resets(vh,at) VALUES(?,?)", (ident["value_hash"], now()))
    audit.log(ident, "Face data deleted", "deleted" if n else "nothing stored")
    return {"deleted": True}


# ------------------------------------------------------------------ PDF report
@app.get("/api/report.pdf")
def report_pdf(ident: dict = Depends(auth.current_identity)):
    scan = _scan_cache(ident["id"])
    if not scan:
        raise HTTPException(409, "Run a scan first.")
    pdf = report.build(ident, scan, copilot.plan(ident["id"], scan, "en"))
    audit.log(ident, "Report downloaded", "PDF")
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="Exposure_Lab_report.pdf"'})


# ------------------------------------------------------------------ admin (role-based)
_admin_misses: dict[int, list[float]] = {}


def admin_identity(ident: dict = Depends(auth.current_identity),
                   x_admin_key: str = Header(default="")) -> dict:
    """Admin = signed in AND knows ADMIN_KEY (set only on the server). An email alone isn't enough:
    in demo mode anyone can see the sign-in code for any email."""
    if not config.ADMIN_KEY:
        raise HTTPException(403, "The admin page is turned off. Set ADMIN_KEY on the server to use it.")
    misses = [t for t in _admin_misses.get(ident["id"], []) if t > now() - 600]
    if len(misses) >= 5:
        raise HTTPException(429, "Too many wrong admin keys. Try again in 10 minutes.")
    if not secrets.compare_digest(x_admin_key.encode(), config.ADMIN_KEY.encode()):
        _admin_misses[ident["id"]] = misses + [now()]
        audit.log(ident, "Admin key", "wrong key")
        raise HTTPException(403, "That admin key isn't right.")
    return ident


def _metric(name: str, path: tuple) -> float | None:
    f = config.BASE_DIR / "ml" / "artifacts" / name
    if not f.exists():
        return None
    x = json.loads(f.read_text())
    for k in path:
        x = x.get(k) if isinstance(x, dict) else None
    return x


def _models_table() -> list[dict]:
    pct = lambda v: f"{v * 100:.2f}% accuracy, measured" if isinstance(v, (int, float)) else None
    rows = [
        {"model": "Scam message checker (Transformer + TF-IDF)", "dataset": "SMS Spam Collection",
         "result": pct(_metric("sms_dl.json", ("test_accuracy",))), "status": "Live" if sms.available() else "Not trained"},
        {"model": "Phishing link checker (character CNN + TF-IDF)", "dataset": "PhiUSIIL",
         "result": pct(_metric("phishing_dl.json", ("test_accuracy",))), "status": "Live" if phishing.available() else "Not trained"},
        {"model": "Breach password model (Random Forest)", "dataset": "HIBP catalogue",
         "result": pct(_metric("metrics.json", ("test_metrics", "accuracy"))), "status": "Live"},
    ]
    fm = _metric("face_lfw_metrics.json", ())
    rows.append({"model": "Face Lock (YuNet + SFace)", "dataset": "LFW face pairs (6,000)",
                 "result": (f"{fm['accuracy_10fold_mean'] * 100:.2f}% pair accuracy; at pass mark {fm['threshold_in_use']}: "
                            f"false accept {fm['at_threshold_in_use']['far'] * 100:.2f}%, false reject "
                            f"{fm['at_threshold_in_use']['frr'] * 100:.2f}%") if fm else None,
                 "status": "Live" if face.available() else "Not installed"})
    im = idcard.metrics()
    rows.append({"model": "ID-card detector (MobileNetV3)", "dataset": im["dataset"]["name"] if im else "MIDV-2020 + everyday photos",
                 "result": pct(im["test_metrics"]["accuracy"]) if im else None,
                 "status": "Live" if idcard.available() else "Not trained"})
    cm = _metric("copilot_eval.json", ())
    rows.append({"model": "AI Copilot", "dataset": "Hand-written test questions",
                 "result": cm.get("summary") if cm else None, "status": config.llm_provider()})
    for r in rows:
        r["result"] = r["result"] or "Not measured yet"
    return rows


@app.get("/api/admin/summary")
def admin_summary(ident: dict = Depends(admin_identity)):
    day = now() - 86400
    with connect() as c:
        q = lambda sql, *a: c.execute(sql, a).fetchone()[0]
        ai_total = q("SELECT COUNT(*) FROM audit_log WHERE action LIKE 'AI %'")
        ai_tpl = q("SELECT COUNT(*) FROM audit_log WHERE action LIKE 'AI %' AND result LIKE 'templates%'")
        stats = {
            "scans_24h": q("SELECT COUNT(*) FROM audit_log WHERE action='Scan' AND at>?", day),
            "verified_users": q("SELECT COUNT(*) FROM identities WHERE verified_at IS NOT NULL"),
            "face_users": q("SELECT COUNT(*) FROM face_templates"),
            "checks": q("SELECT COUNT(*) FROM audit_log WHERE action IN "
                        "('Scam check','Link check','Screenshot check','Photo check')"),
            "ai_requests": ai_total,
            "ai_template_share": round(ai_tpl / ai_total, 3) if ai_total else None,
        }
    audit.log(ident, "Viewed admin dashboard", "")
    return {"stats": stats, "audit": audit.recent(50), "models": _models_table()}


@app.get("/api/admin/audit.csv")
def admin_audit_csv(ident: dict = Depends(admin_identity)):
    audit.log(ident, "Exported audit log", "CSV")
    return Response(audit.to_csv(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="exposure_lab_audit.csv"'})


# ------------------------------------------------------------------ live alerts (WebSocket)
@app.websocket("/api/ws")
async def ws_alerts(ws: WebSocket):
    """Browser opens the socket, then sends {"token": ...} first (keeps the token out of URLs/logs)."""
    await ws.accept()
    try:
        msg = await asyncio.wait_for(ws.receive_json(), timeout=10)
        ident = auth.identity_from_token(str(msg.get("token", "")))
    except (asyncio.TimeoutError, HTTPException, ValueError, AttributeError, KeyError):
        await ws.close(code=4401)
        return
    except WebSocketDisconnect:
        return
    hub.register(ident["id"], ws)
    try:
        await ws.send_json({"type": "ready"})
        while True:
            await ws.receive_text()        # the browser pings every 25 s; nothing else to read
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister(ident["id"], ws)


# ------------------------------------------------------------------ frontend
if config.STATIC_DIR.exists():
    app.mount("/assets", StaticFiles(directory=config.STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = config.STATIC_DIR / path
        if path and f.is_file() and config.STATIC_DIR in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(config.STATIC_DIR / "index.html")
