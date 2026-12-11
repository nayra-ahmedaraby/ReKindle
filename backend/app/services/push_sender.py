"""Web Push delivery with VAPID (owner: Member 2).

send_push_to_patient() sends one notification to every browser the patient
subscribed from. It never raises: a failed push must not stop the scheduler,
because /reminders/active still shows the reminder on the patient view.
"""
import json
import logging
import os
from urllib.parse import urlsplit

from pywebpush import WebPushException, webpush
from sqlalchemy.orm import Session

from app.config import settings
from app.models import PushSubscription

logger = logging.getLogger("rekindle.push")

PUSH_TIMEOUT_SECONDS = 10


def push_problem() -> str | None:
    """Why a push cannot be sent from this server, or None when the settings are complete."""
    if not settings.VAPID_PUBLIC_KEY:
        return "VAPID_PUBLIC_KEY is empty in .env"
    if not settings.VAPID_SUBJECT:
        return "VAPID_SUBJECT is empty in .env"
    key = settings.VAPID_PRIVATE_KEY
    if not key:
        return "VAPID_PRIVATE_KEY is empty in .env"
    if key.endswith(".pem") and not os.path.isfile(key):
        return f"the key file {os.path.basename(key)} is not in the backend folder"
    return None


def push_is_configured() -> bool:
    """True when the VAPID settings needed to send a push are filled in .env."""
    return bool(settings.VAPID_PRIVATE_KEY and settings.VAPID_SUBJECT)


def build_payload(occ: dict) -> str:
    """The JSON the service worker receives in its "push" event."""
    due_at = occ.get("due_at")
    return json.dumps(
        {
            "title": occ["title"],
            "body": occ["message"],
            "event_id": occ.get("event_id"),
            "type": occ.get("type"),
            "due_at": due_at.isoformat() if due_at else None,
        },
        ensure_ascii=False,
    )


def is_allowed_push_endpoint(endpoint: str) -> bool:
    """True for an https address of a push service in PUSH_ALLOWED_HOSTS (or a subdomain of one).

    Without this check anyone could make the server send requests to any address,
    including machines on its own private network.
    """
    try:
        parts = urlsplit(endpoint)
        host = (parts.hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if parts.scheme != "https" or not host or parts.username or parts.password:
        return False
    return any(host == allowed or host.endswith("." + allowed) for allowed in settings.PUSH_ALLOWED_HOSTS)


def push_occurrence(
    db: Session, patient_id: int, occ: dict, skip_ids: frozenset[int] | set[int] = frozenset()
) -> tuple[set[int], int]:
    """Push one occurrence to the patient's subscriptions, except those in skip_ids.

    Returns (ids of the subscriptions that accepted it, how many failed for a
    reason that may pass). Expired subscriptions (HTTP 404 or 410) and ones that
    do not point to a known push service are deleted and are not counted as failed.
    """
    if not push_is_configured():
        logger.warning("Push skipped: VAPID_PRIVATE_KEY / VAPID_SUBJECT are not set in .env")
        return set(), 0

    subs = db.query(PushSubscription).filter_by(patient_id=patient_id).all()
    payload = build_payload(occ)
    # The notification is useless once the reminder is off the screen
    ttl = settings.REMINDER_DISPLAY_MINUTES * 60
    delivered: set[int] = set()
    failed = 0
    for sub in subs:
        if sub.id in skip_ids:
            continue
        if not is_allowed_push_endpoint(sub.endpoint):
            logger.warning("Subscription %s removed: its endpoint is not a known push service", sub.id)
            db.delete(sub)
            continue
        try:
            webpush(
                subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                data=payload,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                # A new dict every time: pywebpush writes the push service address into it
                vapid_claims={"sub": settings.VAPID_SUBJECT},
                ttl=ttl,
                timeout=PUSH_TIMEOUT_SECONDS,
            )
            delivered.add(sub.id)
        except WebPushException as ex:
            code = ex.response.status_code if ex.response is not None else None
            if code in (404, 410):
                # The browser unsubscribed or the subscription expired
                db.delete(sub)
            else:
                failed += 1
                logger.warning("Push to subscription %s failed (HTTP %s): %s", sub.id, code, ex)
        except Exception as ex:  # network errors, a bad key file, ...
            failed += 1
            logger.warning("Push to subscription %s failed: %s", sub.id, ex)
    db.commit()
    return delivered, failed


def send_push_to_patient(db: Session, patient_id: int, occ: dict) -> bool:
    """Push one occurrence to all of the patient's subscriptions.

    Returns True if at least one browser accepted it.
    """
    delivered, _failed = push_occurrence(db, patient_id, occ)
    return bool(delivered)
