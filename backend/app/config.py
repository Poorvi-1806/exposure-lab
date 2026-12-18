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

# Encryption at rest (crypto.py). Defaults to SECRET_KEY; set its own value to rotate separately.
DATA_KEY = os.getenv("DATA_KEY") or SECRET_KEY

# Admin role: comma-separated emails. Empty + demo mode = admin view open to every verified
# user (it only ever shows totals and pseudonymous IDs), clearly labelled in the UI.
ADMIN_EMAILS = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}

# AI Copilot. Free keys: Gemini (Google AI Studio) or Groq (console.groq.com). Optional:
# with no key the Copilot answers from built-in templates.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant").strip()
LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "15"))

# Face Lock (YuNet detector + SFace recogniser, OpenCV Zoo).
FACE_MODEL_DIR = BASE_DIR / "ml" / "artifacts" / "face"
# Switch off on a very small server if memory runs out (Face Lock adds ~100 MB while a check runs).
FACE_LOCK_ENABLED = _bool("FACE_LOCK_ENABLED", True)
# 0.363 is OpenCV's published cosine threshold for SFace (samples/dnn/face_detect.py).
# Re-check it with `python -m ml.eval_face_lfw` and set the value it reports.
FACE_THRESHOLD = float(os.getenv("FACE_THRESHOLD", "0.363"))
FACE_MAX_FAILS = 3
MAX_IMAGE_BYTES = 4 * 1024 * 1024


def llm_provider() -> str:
    return "gemini" if GEMINI_API_KEY else "groq" if GROQ_API_KEY else "templates"


def capabilities() -> dict:
    return {
        "live_breach_lookup": bool(HIBP_API_KEY),
        "email_delivery": not DEMO_OTP,
        "sms_delivery": False,
        "demo_otp": DEMO_OTP,
        "monitor_interval_minutes": MONITOR_INTERVAL_MINUTES,
        "ai_provider": llm_provider(),
    }
