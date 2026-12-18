"""Tests for the upgrade: encryption, audit/admin, live alerts, AI Copilot (with and without an AI
service), Face Lock, Photo check, screenshot check and the PDF report.
Run from backend/:  python -m pytest -q
"""
import base64
import io
import os
import sqlite3
import tempfile

os.environ.setdefault("DATABASE_PATH", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["ENABLE_SCHEDULER"] = "false"
for k in ("SMTP_HOST", "HIBP_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "ADMIN_KEY"):
    os.environ.pop(k, None)

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app import config, copilot, crypto, face, llm, photo  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def login(c, value):
    r = c.post("/api/auth/request", json={"kind": "email", "value": value}).json()
    s = c.post("/api/auth/verify", json={"kind": "email", "value": r["sent_to"], "code": r["demo_code"]}).json()
    return {"Authorization": f"Bearer {s['token']}"}, s["token"]


def jpeg(img_bgr, exif=None) -> str:
    pil = Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB))
    buf = io.BytesIO()
    pil.save(buf, "JPEG", **({"exif": exif} if exif is not None else {}))
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def sample_face():
    """Public-domain NASA portrait shipped with scikit-image (test-only dependency)."""
    skd = pytest.importorskip("skimage.data")
    return cv2.cvtColor(skd.astronaut(), cv2.COLOR_RGB2BGR)


# ------------------------------------------------------------------ encryption at rest
def test_email_never_stored_in_plain_text(client):
    email = "secret.person@example.com"
    login(client, email)
    raw = open(config.DATABASE_PATH, "rb").read()
    assert email.encode() not in raw, "the email must only be stored encrypted"
    con = sqlite3.connect(config.DATABASE_PATH)
    v, enc = con.execute("SELECT value, value_enc FROM identities WHERE value=?",
                         (crypto.blind_index(email),)).fetchone()
    assert v.startswith("vh:") and crypto.decrypt(enc) == email


def test_old_plaintext_database_is_migrated(tmp_path, monkeypatch):
    from app import db
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE identities (id INTEGER PRIMARY KEY, kind TEXT, value TEXT UNIQUE, verified_at REAL,"
                " monitor INTEGER DEFAULT 0, demo INTEGER DEFAULT 1, last_scan_at REAL, known_breaches TEXT DEFAULT '[]')")
    con.execute("INSERT INTO identities(kind,value) VALUES('email','old@example.com')")
    con.commit()
    con.close()
    monkeypatch.setattr(config, "DATABASE_PATH", path)
    db.init_db()
    row = sqlite3.connect(path).execute("SELECT value, value_enc FROM identities").fetchone()
    assert row[0] == crypto.blind_index("old@example.com") and crypto.decrypt(row[1]) == "old@example.com"


# ------------------------------------------------------------------ privacy: redaction before the AI
def test_redaction_removes_personal_numbers():
    t = llm.redact("Mail me at a.b@x.in or +91 98765 43210, Aadhaar 2345 6789 0124, PAN ABCDE1234F, in 2021")
    assert "@" not in t and "98765" not in t and "6789" not in t and "ABCDE1234F" not in t
    assert "2021" in t, "years must survive"


# ------------------------------------------------------------------ AI Copilot
def _scan(client, h):
    return client.post("/api/scan", json={"demo": True}, headers=h).json()


def test_copilot_templates_without_key(client):
    h, _ = login(client, "copilot@example.com")
    _scan(client, h)
    p = client.post("/api/ai/plan", json={"lang": "en"}, headers=h).json()
    assert p["provider"] == "templates" and p["status"] == "no key" and 1 <= len(p["steps"]) <= 3
    assert all(s["source"] for s in p["steps"])
    hi = client.post("/api/ai/plan", json={"lang": "hi"}, headers=h).json()
    assert "note" in hi, "without the AI, a translation request must say it's showing English"
    off = client.post("/api/ai/ask", json={"question": "Who will win the cricket match?"}, headers=h).json()
    assert off["refused"]
    on = client.post("/api/ai/ask", json={"question": "What can someone do with my phone number?"}, headers=h).json()
    assert not on["refused"] and on["sources"]


def test_copilot_drops_invented_sources(monkeypatch):
    scan = {"at": 1.0, "mode": "demo", "breaches": [], "threats": [],
            "assessment": {"score": 10, "level": "Low", "summary": "", "breakdown": []}}
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(llm, "_call_gemini", lambda s, u: '{"summary": "ok", "steps": ['
                        '{"text": "Real step", "fact_id": "g-otp"}, {"text": "Invented", "fact_id": "X99"}]}')
    p = copilot.plan(999, scan, "en")
    assert p["status"] == "ai" and [s["text"] for s in p["steps"]] == ["Real step"]


def test_copilot_prompt_never_contains_email(monkeypatch):
    seen = {}
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")

    def fake(system, user):
        seen["prompt"] = user
        return '{"on_topic": true, "answer": "x", "fact_ids": ["g-otp"]}'
    monkeypatch.setattr(llm, "_call_gemini", fake)
    copilot.ask(None, "my email is me@example.com and phone 9876543210, is that bad?")
    assert "me@example.com" not in seen["prompt"] and "9876543210" not in seen["prompt"]


def test_copilot_timeout_falls_back(monkeypatch):
    import httpx
    monkeypatch.setattr(config, "GEMINI_API_KEY", "test-key")

    def slow(system, user):
        raise httpx.ReadTimeout("slow")
    monkeypatch.setattr(llm, "_call_gemini", slow)
    r = copilot.ask(None, "How do I report a scam call?")
    assert r["status"] == "timeout" and r["provider"] == "templates" and r["answer"]


# ------------------------------------------------------------------ number rules
def test_aadhaar_checksum_and_formats():
    assert photo.verhoeff_ok("234567890124") and not photo.verhoeff_ok("234567890125")
    kinds = {n["kind"] for n in photo.find_numbers("ID 2345 6789 0124, PAN ABCDE1234F, call 9876543210")}
    assert kinds == {"aadhaar", "pan", "phone"}
    assert photo.find_numbers("2345 6789 0125") == [], "a number failing the checksum is not reported"


# ------------------------------------------------------------------ Photo check
def _photo_with_problems():
    img = sample_face()
    canvas = np.full((700, 900, 3), 235, np.uint8)
    canvas[40:552, 40:552] = img
    canvas[60:260, 640:840] = cv2.resize(img, (200, 200))
    cv2.putText(canvas, "2345 6789 0124", (80, 640), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (20, 20, 20), 3)
    ex = Image.new("RGB", (1, 1)).getexif()
    ex[0x010F] = "DemoPhone"
    ex[0x8825] = {1: "N", 2: (12.0, 58.0, 12.0), 3: "E", 4: (77.0, 35.0, 24.0)}
    return jpeg(canvas, ex)


@pytest.mark.skipif(not photo.ocr_available(), reason="Tesseract not installed")
def test_photo_check_finds_and_cleans(client):
    h, _ = login(client, "photo@example.com")
    r = client.post("/api/tools/check-photo", json={"image": _photo_with_problems()}, headers=h).json()
    ids = {f["id"] for f in r["findings"]}
    assert {"gps", "aadhaar", "faces", "device"} <= ids
    clean = Image.open(io.BytesIO(base64.b64decode(r["clean_image"].split(",")[1])))
    assert not dict(clean.getexif()), "clean copy must carry no metadata"
    text, _ = photo.read_text(cv2.cvtColor(np.asarray(clean), cv2.COLOR_RGB2BGR))
    assert "0124" not in text, "the number must be unreadable in the clean copy"


def test_photo_rejects_non_images(client):
    h, _ = login(client, "photo2@example.com")
    r = client.post("/api/tools/check-photo", json={"image": base64.b64encode(b"not a picture" * 5).decode()}, headers=h)
    assert r.status_code == 422


# ------------------------------------------------------------------ screenshot scam check
def _text_image(lines):
    img = np.full((60 + 50 * len(lines), 1100, 3), 255, np.uint8)
    for i, ln in enumerate(lines):
        cv2.putText(img, ln, (20, 55 + 50 * i), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (0, 0, 0), 2)
    return jpeg(img)


@pytest.mark.skipif(not photo.ocr_available(), reason="Tesseract not installed")
def test_screenshot_check(client):
    h, _ = login(client, "shot@example.com")
    r = client.post("/api/tools/check-screenshot", headers=h, json={"image": _text_image([
        "URGENT! You have won a Rs 50,000 prize.", "Claim now: call 09061701461 or",
        "visit claim-prize-now.top before it expires"])}).json()
    assert r["readable"] and "prize" in r["text"].lower() and r["result"]["verdict"] in ("likely scam", "suspicious")
    blank = client.post("/api/tools/check-screenshot", headers=h, json={"image": _text_image(["hi"])}).json()
    assert blank["readable"] is False and "result" not in blank, "unreadable screenshots get no verdict"


# ------------------------------------------------------------------ Face Lock
def _frames(img):
    return [jpeg(img)] * 3


def test_face_lock_end_to_end(client, monkeypatch):
    if not face.available():
        pytest.skip("face models missing")
    img = sample_face()
    h, _ = login(client, "face@example.com")
    ch = client.post("/api/face/challenge", json={"purpose": "enroll"}, headers=h).json()
    assert ch["sequence"][0] == "center" and set(ch["sequence"][1:]) == {"left", "right"}
    # a still photo can't turn its head -> liveness fails
    r = client.post("/api/face/enroll", headers=h, json={"challenge_id": ch["challenge_id"],
                                                         "frames": _frames(img), "consent": True})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_turn"
    # simulate a real head turn (the yaw of each frame in the requested order)
    def staged(seq):
        it = iter({"center": 0.0, "left": 0.3, "right": -0.3}[p] for p in seq)
        return lambda f: next(it)
    ch = client.post("/api/face/challenge", json={"purpose": "enroll"}, headers=h).json()
    no_consent = client.post("/api/face/enroll", headers=h, json={"challenge_id": ch["challenge_id"], "frames": _frames(img)})
    assert no_consent.status_code == 422
    ch = client.post("/api/face/challenge", json={"purpose": "enroll"}, headers=h).json()
    monkeypatch.setattr(face, "yaw", staged(ch["sequence"]))
    r = client.post("/api/face/enroll", headers=h, json={"challenge_id": ch["challenge_id"],
                                                         "frames": _frames(img), "consent": True})
    assert r.status_code == 200, r.text
    token = r.json()["face_token"]
    assert "face@example.com" not in token, "the face token is encrypted"
    assert client.get("/api/me", headers=h).json()["face"]["enrolled"]
    # sign in with the face
    ch = client.post("/api/face/challenge", json={"purpose": "login", "kind": "email", "value": "face@example.com"}).json()
    monkeypatch.setattr(face, "yaw", staged(ch["sequence"]))
    r = client.post("/api/face/login", json={"challenge_id": ch["challenge_id"], "frames": _frames(img)})
    assert r.status_code == 200 and r.json()["token"] and r.json()["score"] >= config.FACE_THRESHOLD
    # challenge can't be replayed
    assert client.post("/api/face/login", json={"challenge_id": ch["challenge_id"], "frames": _frames(img)}).status_code == 400
    # free-plan restart wipes the database: the browser's face token still signs the user in
    con = sqlite3.connect(config.DATABASE_PATH)
    iid = con.execute("SELECT id FROM identities WHERE value=?", (crypto.blind_index("face@example.com"),)).fetchone()[0]
    for t in ("face_templates", "sessions", "otps"):
        con.execute(f"DELETE FROM {t} WHERE {'identity_id' if t != 'otps' else 'identity_value'}=?",
                    (iid if t != "otps" else crypto.blind_index("face@example.com"),))
    con.execute("DELETE FROM identities WHERE id=?", (iid,))
    con.commit()
    no_token = client.post("/api/face/challenge", json={"purpose": "login", "kind": "email", "value": "face@example.com"}).json()
    r = client.post("/api/face/login", json={"challenge_id": no_token["challenge_id"], "frames": _frames(img)})
    assert r.json()["detail"]["code"] == "not_set_up"
    ch = client.post("/api/face/challenge", json={"purpose": "login", "kind": "email", "value": "face@example.com",
                                                  "face_token": token}).json()
    monkeypatch.setattr(face, "yaw", staged(ch["sequence"]))
    r = client.post("/api/face/login", json={"challenge_id": ch["challenge_id"], "frames": _frames(img)})
    assert r.status_code == 200, r.text
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    # someone else's token can't be used for this email
    bad = client.post("/api/face/challenge", json={"purpose": "login", "kind": "email", "value": "other@example.com",
                                                   "face_token": token}).json()
    assert client.post("/api/face/login", json={"challenge_id": bad["challenge_id"], "frames": _frames(img)}).status_code == 400
    # someone else's face: replace the stored code with a different person's (random vector)
    other = np.random.default_rng(0).normal(size=128).astype(np.float32)
    con = sqlite3.connect(config.DATABASE_PATH)
    con.execute("UPDATE face_templates SET emb_enc=?", (crypto.encrypt_bytes(face.pack(other / np.linalg.norm(other))),))
    con.commit()
    for i in range(3):
        ch = client.post("/api/face/challenge", json={"purpose": "login", "kind": "email", "value": "face@example.com"}).json()
        monkeypatch.setattr(face, "yaw", staged(ch["sequence"]))
        r = client.post("/api/face/login", json={"challenge_id": ch["challenge_id"], "frames": _frames(img)})
        assert r.status_code == 400 and r.json()["detail"]["code"] in ("no_match", "locked")
    assert client.get("/api/me", headers=h).json()["face"]["locked"], "3 misses lock Face Lock"
    assert client.post("/api/face/challenge", json={"purpose": "login", "kind": "email",
                                                    "value": "face@example.com"}).json()["detail"]["code"] == "locked"
    # an email code unlocks it again, and the user can delete their face data
    h2, _ = login(client, "face@example.com")
    assert not client.get("/api/me", headers=h2).json()["face"]["locked"]
    assert client.delete("/api/face", headers=h2).json()["deleted"]
    assert not client.get("/api/me", headers=h2).json()["face"]["enrolled"]
    # after "Delete my face data", the old face token no longer works
    ch = client.post("/api/face/challenge", json={"purpose": "login", "kind": "email", "value": "face@example.com",
                                                  "face_token": token}).json()
    r = client.post("/api/face/login", json={"challenge_id": ch["challenge_id"], "frames": _frames(img)})
    assert r.json()["detail"]["code"] == "not_set_up"


def test_face_unknown_email_looks_the_same(client):
    if not face.available():
        pytest.skip("face models missing")
    ch = client.post("/api/face/challenge", json={"purpose": "login", "kind": "email", "value": "nobody@example.com"})
    assert ch.status_code == 200, "no account guessing: unknown emails still get a challenge"
    r = client.post("/api/face/login", json={"challenge_id": ch.json()["challenge_id"], "frames": ["x" * 30] * 3})
    assert r.status_code == 400


def test_dark_frame_is_rejected():
    if not face.available():
        pytest.skip("face models missing")
    dark = (sample_face() * 0.15).astype(np.uint8)
    with pytest.raises(face.FaceError) as e:
        face.check_attempt(_frames(dark), ["center", "left", "right"])
    assert e.value.code == "too_dark"


# ------------------------------------------------------------------ admin, audit, report, live alerts
def test_admin_needs_the_admin_key(client, monkeypatch):
    h, _ = login(client, "user@example.com")
    assert client.get("/api/admin/summary", headers=h).status_code == 403, "off when ADMIN_KEY is not set"
    monkeypatch.setattr(config, "ADMIN_KEY", "s3cret-key")
    assert client.get("/api/admin/summary", headers=h).status_code == 403, "signed in is not enough"
    assert client.get("/api/admin/summary", headers={**h, "X-Admin-Key": "wrong"}).status_code == 403
    s = client.get("/api/admin/summary", headers={**h, "X-Admin-Key": "s3cret-key"}).json()
    assert "scans_24h" in s["stats"] and s["models"]
    assert all("@" not in r["actor"] for r in s["audit"]), "audit log must not contain emails"
    assert client.get("/api/admin/audit.csv", headers={**h, "X-Admin-Key": "s3cret-key"}).text.startswith("id,")
    assert "is_admin" not in client.get("/api/me", headers=h).json()


def test_report_pdf(client):
    h, _ = login(client, "report@example.com")
    assert client.get("/api/report.pdf", headers=h).status_code == 409
    _scan(client, h)
    r = client.get("/api/report.pdf", headers=h)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    from app import report
    with sqlite3.connect(config.DATABASE_PATH) as con:
        import json as _j
        scan = _j.loads(con.execute("SELECT data FROM scan_cache ORDER BY at DESC LIMIT 1").fetchone()[0])
    todo = report.action_plan(scan)
    assert todo and todo[-1]["title"] == "If something goes wrong" and all(t["minutes"] > 0 for t in todo)
    assert b"report@example.com" not in r.content


def test_live_alert_over_websocket(client):
    h, token = login(client, "live@example.com")
    _scan(client, h)
    with client.websocket_connect("/api/ws") as ws:
        ws.send_json({"token": token})
        assert ws.receive_json()["type"] == "ready"
        client.post("/api/monitoring", json={"enabled": True}, headers=h)
        added = client.post("/api/monitoring/simulate", headers=h).json()["added"]
        msg = ws.receive_json()
        assert msg["type"] == "alert" and added.lower()[:4] in msg["title"].lower()


def test_websocket_rejects_bad_token(client):
    from starlette.websockets import WebSocketDisconnect
    with client.websocket_connect("/api/ws") as ws:
        ws.send_json({"token": "nope"})
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
