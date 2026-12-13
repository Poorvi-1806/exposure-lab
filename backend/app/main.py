"""Exposure Lab API.  Run:  uvicorn app.main:app --reload  (from backend/)"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, config, deletion, monitor, phishing, risk, sms, sources
from .db import connect, init_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    risk.model_bundle()          # fail fast if the model file is missing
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


# ------------------------------------------------------------------ public
@app.get("/api/health")
def health():
    return {"ok": True, "breaches_in_catalogue": len(sources.catalogue())}


@app.get("/api/config")
def get_config():
    return {**config.capabilities(), "attribution": {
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
        "threats": risk.threats(breaches["items"]),
    }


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
        row = dict(c.execute("SELECT * FROM identities WHERE id=?", (ident["id"],)).fetchone())
    new = monitor.check_identity(row, extra_demo=_extra_demo(ident["id"]))
    return {"new_exposures": new}


@app.post("/api/monitoring/simulate")
def simulate_new_exposure(ident: dict = Depends(auth.current_identity)):
    """Demo only: add one more real catalogue breach to this identity's sample set,
    then run the monitor so the alert pipeline can be seen end to end."""
    with connect() as c:
        row = dict(c.execute("SELECT * FROM identities WHERE id=?", (ident["id"],)).fetchone())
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
    return phishing.check(body.url)


@app.post("/api/tools/check-message")
def check_message(body: MessageIn, ident: dict = Depends(auth.current_identity)):
    if not sms.available():
        raise HTTPException(503, "The message checker isn't trained yet. Run: python -m ml.train_sms")
    return sms.check(body.text)


# ------------------------------------------------------------------ frontend
if config.STATIC_DIR.exists():
    app.mount("/assets", StaticFiles(directory=config.STATIC_DIR / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = config.STATIC_DIR / path
        if path and f.is_file() and config.STATIC_DIR in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(config.STATIC_DIR / "index.html")
