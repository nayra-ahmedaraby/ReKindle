import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./rekindle.db")
    PATIENT_ID = int(os.getenv("PATIENT_ID", "1"))
    REMINDER_DISPLAY_MINUTES = int(os.getenv("REMINDER_DISPLAY_MINUTES", "5"))
    VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY", "")
    VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY", "")
    VAPID_SUBJECT = os.getenv("VAPID_SUBJECT", "")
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


settings = Settings()
