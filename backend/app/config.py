"""Runtime configuration, read from environment variables (see .env.example)."""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


APP_NAME = "Exposure Lab"
SECRET_KEY = os.getenv("SECRET_KEY") or secrets.token_hex(32)
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", str(BASE_DIR / "data" / "exposure_lab.db")))
CATALOGUE_PATH = BASE_DIR / "data" / "hibp_breaches.json"
MODEL_PATH = BASE_DIR / "ml" / "artifacts" / "model.joblib"
METRICS_PATH = BASE_DIR / "ml" / "artifacts" / "metrics.json"
STATIC_DIR = Path(os.getenv("STATIC_DIR", str(BASE_DIR / "static")))

# Have I Been Pwned - https://haveibeenpwned.com/API/v3
HIBP_API_KEY = os.getenv("HIBP_API_KEY", "").strip()
HIBP_BASE = "https://haveibeenpwned.com/api/v3"
HIBP_USER_AGENT = os.getenv("HIBP_USER_AGENT", "ExposureLab-portfolio-project")

# Email (Gmail: smtp.gmail.com / 587 / an App Password)
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", SMTP_USER)

# When true, OTP codes are returned to the UI (clearly labelled) instead of
# requiring email delivery. Automatically on when SMTP isn't configured.
SMTP_READY = bool(SMTP_HOST and SMTP_USER and SMTP_PASSWORD)
DEMO_OTP = _bool("DEMO_OTP", False) or not SMTP_READY

OTP_TTL_SECONDS = 600
OTP_MAX_ATTEMPTS = 5
OTP_MAX_REQUESTS_PER_10_MIN = 3
SESSION_TTL_HOURS = 24

MONITOR_INTERVAL_MINUTES = int(os.getenv("MONITOR_INTERVAL_MINUTES", "60"))
ENABLE_SCHEDULER = _bool("ENABLE_SCHEDULER", True)

CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]


def capabilities() -> dict:
    return {
        "live_breach_lookup": bool(HIBP_API_KEY),
        "email_delivery": not DEMO_OTP,
        "sms_delivery": False,
        "demo_otp": DEMO_OTP,
        "monitor_interval_minutes": MONITOR_INTERVAL_MINUTES,
    }
