"""End-to-end API tests: verification gate -> scan -> risk -> actions -> monitoring -> alerts.
Run from backend/:  python -m pytest -q
"""
import os
import tempfile

os.environ["DATABASE_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["ENABLE_SCHEDULER"] = "false"
os.environ.pop("SMTP_HOST", None)
os.environ.pop("HIBP_API_KEY", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.features import FEATURE_NAMES, breach_features, storage_label  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def login(c, value="tester@example.com", kind="email"):
    r = c.post("/api/auth/request", json={"kind": kind, "value": value}).json()
    assert r["delivery"] == "demo"
    s = c.post("/api/auth/verify", json={"kind": kind, "value": r["sent_to"], "code": r["demo_code"]}).json()
    return {"Authorization": f"Bearer {s['token']}"}


def test_labels():
    assert storage_label("passwords stored as unsalted MD5 hashes") == 1
    assert storage_label("passwords stored as bcrypt hashes") == 0
    assert storage_label("either an MD5 or bcrypt password hash") == 1
    assert storage_label("names and email addresses") is None


def test_features_ignore_description():
    b = {"BreachDate": "2016-01-01", "AddedDate": "2016-06-01T00:00:00Z", "PwnCount": 1000,
         "DataClasses": ["Passwords", "Names"], "Domain": "x.com", "Description": "plain text"}
    a = breach_features(b)
    b["Description"] = "bcrypt"
    assert a == breach_features(b), "Description must not influence features (label leakage)"
    assert len(a) == len(FEATURE_NAMES)


def test_scan_requires_verification(client):
    assert client.post("/api/scan", json={"demo": True}).status_code == 401


def test_wrong_code_rejected(client):
    client.post("/api/auth/request", json={"kind": "email", "value": "wrong@example.com"})
    r = client.post("/api/auth/verify", json={"kind": "email", "value": "wrong@example.com", "code": "000001"})
    assert r.status_code == 400


def test_full_flow(client):
    h = login(client)
    s = client.post("/api/scan", json={"demo": True}, headers=h).json()
    a = s["assessment"]
    assert 0 <= a["score"] <= 100 and a["level"] in {"Safe", "Low", "Moderate", "High Danger"}
    assert {b["key"] for b in a["breakdown"]} >= {"passwords", "phone_numbers", "home_address", "financial_ids"}
    assert s["sources"]["breaches"]["mode"] == "demo"
    for b in a["breaches"]:
        p = b["weak_password_probability"]
        assert p is None or 0 <= p <= 1

    # actions lower the score
    before = a["score"]
    client.post("/api/actions", json={"action": "2fa"}, headers=h)
    for b in a["breaches"]:
        if b["weak_password_probability"] is not None:
            client.post("/api/actions", json={"action": f"password:{b['name']}"}, headers=h)
    after = client.post("/api/scan", json={"demo": True}, headers=h).json()["assessment"]["score"]
    assert after <= before

    # live mode without a key is reported as incomplete, never as "Safe"
    live = client.post("/api/scan", json={"demo": False}, headers=h).json()
    assert live["sources"]["breaches"]["status"] == "unavailable" and live["assessment"].get("incomplete")

    # monitoring -> simulated new breach -> alert
    client.post("/api/scan", json={"demo": True}, headers=h)
    client.post("/api/monitoring", json={"enabled": True}, headers=h)
    sim = client.post("/api/monitoring/simulate", headers=h).json()
    assert sim["new_exposures"] == 1
    alerts = client.get("/api/alerts", headers=h).json()
    assert alerts["unread"] >= 1
    assert alerts["alerts"][0]["title"].startswith("New exposure:")
    assert alerts["alerts"][0]["demo"] == 1

    d = client.post("/api/actions/deletion-request", json={"company": "Acme"}, headers=h).json()
    assert "Section 12" in d["text"] and "Acme" in d["text"]
    # attack scenarios are worked out from the leaked data
    assert s["threats"] and all(t["fixes"] for t in s["threats"])
    # demo breaches are Indian companies only
    from app.sources import catalogue, is_indian
    assert all(is_indian(catalogue()[b["name"]]) for b in s["assessment"]["breaches"])


def test_public_web_and_apps(client):
    h = login(client, "apps@example.com")
    client.post("/api/apps", json={"name": "Test app", "connected_on": "2022-01-05", "data_shared": ["Location"]}, headers=h)
    s = client.post("/api/scan", json={"demo": False}, headers=h).json()
    assert isinstance(s["threats"], list)
    assert any(a["name"] == "Test app" for a in s["sources"]["apps"]["items"])
    assert any(e["label"] == "Test app" for e in s["timeline"])


def test_phone_verification(client):
    h = login(client, "+91 98765 43210", kind="phone")
    s = client.post("/api/scan", json={"demo": False}, headers=h).json()
    assert s["identity"]["value"] == "+919876543210"
    assert s["sources"]["breaches"]["status"] == "unavailable"   # no key configured in tests
    assert "email" in s["sources"]["public_web"]["paste_note"].lower()


def test_otp_rate_limit(client):
    for _ in range(3):
        client.post("/api/auth/request", json={"kind": "email", "value": "rl@example.com"})
    assert client.post("/api/auth/request", json={"kind": "email", "value": "rl@example.com"}).status_code == 429


# ---------------------------------------------------------------- checkers
from app import phishing, sms  # noqa: E402


def test_host_only_features_ignore_scheme_www_and_path():
    a = phishing.lexical(phishing.host_of("https://www.example.com/login?x=1"))
    b = phishing.lexical(phishing.host_of("example.com"))
    assert a == b, "scheme, www and path must not reach the model (dataset shortcut)"


def test_sms_template_key_groups_number_variants():
    assert sms.template_key("Call 0871-872-9758 NOW") == sms.template_key("call 0800-111-2222   now")


@pytest.mark.skipif(not (phishing.available() and sms.available()), reason="checker models not trained")
def test_checker_endpoints(client):
    h = login(client, "checker@example.com")
    assert client.post("/api/tools/check-message", json={"text": "hi"}).status_code == 401
    r = client.post("/api/tools/check-message", headers=h, json={
        "text": "URGENT! You have won a 2000 cash prize. Call 09061701461 now to claim. T&C apply"}).json()
    assert r["scam_probability"] > 0.5 and r["red_flags"]
    r = client.post("/api/tools/check-message", headers=h, json={"text": "Ok I'll see you at the station at 6"}).json()
    assert r["scam_probability"] < 0.5
    r = client.post("/api/tools/check-link", headers=h, json={"url": "https://www.amazon.in/your-orders"}).json()
    assert r["website"] == "amazon.in" and 0 <= r["phishing_probability"] <= 1
    m = client.get("/api/model").json()
    assert m["sms"]["target_90pct_met"] is True
