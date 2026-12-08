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
    # The team's test pages (/push-test/, /chat-test/). Set to false outside development.
    TEST_PAGES = os.getenv("TEST_PAGES", "true").strip().lower() in ("1", "true", "yes")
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


settings = Settings()
