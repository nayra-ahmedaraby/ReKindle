import os
from pathlib import Path

from dotenv import load_dotenv

# The backend folder: .env, the database and the VAPID key are found here,
# whatever folder the server is started from.
BACKEND_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BACKEND_DIR / ".env")
load_dotenv()


def _database_url() -> str:
    url = os.getenv("DATABASE_URL", "sqlite:///./rekindle.db")
    prefix = "sqlite:///./"
    if url.startswith(prefix):
        return "sqlite:///" + (BACKEND_DIR / url[len(prefix):]).as_posix()
    return url


def _key_path(value: str) -> str:
    """A relative .pem file name means a file in the backend folder."""
    if value.endswith(".pem") and not os.path.isabs(value) and (BACKEND_DIR / value).is_file():
        return str(BACKEND_DIR / value)
    return value


def _list(name: str, default: str) -> list[str]:
    return [v.strip().lower() for v in os.getenv(name, default).split(",") if v.strip()]


class Settings:
    DATABASE_URL = _database_url()
    PATIENT_ID = int(os.getenv("PATIENT_ID", "1"))
    REMINDER_DISPLAY_MINUTES = int(os.getenv("REMINDER_DISPLAY_MINUTES", "5"))
    VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY", "")
    VAPID_PRIVATE_KEY = _key_path(os.getenv("VAPID_PRIVATE_KEY", ""))
    VAPID_SUBJECT = os.getenv("VAPID_SUBJECT", "")
    # Push services a browser subscription may point to (a host or any of its subdomains).
    # The server only ever sends pushes to these, never to an arbitrary address.
    PUSH_ALLOWED_HOSTS = _list(
        "PUSH_ALLOWED_HOSTS",
        "fcm.googleapis.com,android.googleapis.com,push.services.mozilla.com,notify.windows.com,push.apple.com",
    )
    # Limits that keep the chatbot prompt inside the LLM's token limit
    FACT_MAX_CHARS = int(os.getenv("FACT_MAX_CHARS", "500"))
    MAX_ACTIVE_FACTS = int(os.getenv("MAX_ACTIVE_FACTS", "100"))
    LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")
    LLM_API_KEY = os.getenv("LLM_API_KEY", "")
    LLM_MODEL = os.getenv("LLM_MODEL", "")
    # Optional: "low", "medium" or "high" for reasoning models. Empty = not sent at all.
    LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT", "").strip()
    # Optional second model, used when the first one is unavailable (rate limit, outage).
    # An empty LLM_BACKUP_BASE_URL / LLM_BACKUP_API_KEY means "same as the main one".
    LLM_BACKUP_BASE_URL = os.getenv("LLM_BACKUP_BASE_URL", "")
    LLM_BACKUP_API_KEY = os.getenv("LLM_BACKUP_API_KEY", "")
    LLM_BACKUP_MODEL = os.getenv("LLM_BACKUP_MODEL", "")
    # How long to wait for one answer. With a backup model, the main model gets only
    # LLM_SWITCH_SECONDS before the backup is asked, so a stuck call costs seconds, not half a minute.
    LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", "15"))
    LLM_SWITCH_SECONDS = float(os.getenv("LLM_SWITCH_SECONDS", "8"))

    # All stored times are wall-clock times in this zone
    TIMEZONE = os.getenv("TIMEZONE", "Africa/Cairo")

    # Origins allowed to call the API from a browser: "*" or a comma-separated list
    CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]

    # Caregiver sign-in. While AUTH_REQUIRED is false, no endpoint asks for a token.
    AUTH_REQUIRED = os.getenv("AUTH_REQUIRED", "false").strip().lower() in ("1", "true", "yes")
    AUTH_SECRET = os.getenv("AUTH_SECRET", "")
    AUTH_TOKEN_HOURS = int(os.getenv("AUTH_TOKEN_HOURS", "12"))
    CAREGIVER_USERNAME = os.getenv("CAREGIVER_USERNAME", "caregiver")
    CAREGIVER_PASSWORD = os.getenv("CAREGIVER_PASSWORD", "")
    # Wrong passwords allowed per username and address before sign-in is paused
    LOGIN_MAX_FAILURES = int(os.getenv("LOGIN_MAX_FAILURES", "5"))
    LOGIN_LOCK_MINUTES = int(os.getenv("LOGIN_LOCK_MINUTES", "5"))


    # The built web app (frontend/dist, made by "npm run build"), served at / when it exists
    FRONTEND_DIR = os.getenv("FRONTEND_DIR", str(BACKEND_DIR.parent / "frontend" / "dist"))

    # Face recognition (runs in the browser; the server only stores the profiles)
    # The folder of the face web app, served at /face/ when it exists
    FACE_WEB_DIR = os.getenv("FACE_WEB_DIR", str(BACKEND_DIR.parent / "face_recognition" / "web"))
    # Must match web/js/locked.js: embeddings of another model are refused
    FACE_MODEL_VERSION = os.getenv("FACE_MODEL_VERSION", "arcface-w600k_mbf")
    FACE_MATCH_TAU = float(os.getenv("FACE_MATCH_TAU", "0.28"))
    # How long an enrollment link sent to a relative stays valid
    FACE_INVITE_HOURS = int(os.getenv("FACE_INVITE_HOURS", "48"))
    # The patient's device sends this key to download the profiles. Empty = open,
    # allowed only while AUTH_REQUIRED is false.
    FACE_DEVICE_KEY = os.getenv("FACE_DEVICE_KEY", "")
    # The address relatives reach the server at, e.g. https://rekindle.example.com
    # Empty = the address the caregiver's own request came to.
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")


settings = Settings()
