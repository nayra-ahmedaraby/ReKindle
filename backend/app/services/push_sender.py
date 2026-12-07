"""Web Push delivery with VAPID (owner: Member 2).

send_push_to_patient() sends one notification to every browser the patient
subscribed from. It never raises: a failed push must not stop the scheduler,
because /reminders/active still shows the reminder on the patient view.
"""
import json
import logging

from pywebpush import WebPushException, webpush
from sqlalchemy.orm import Session

from app.config import settings
from app.models import PushSubscription

logger = logging.getLogger("rekindle.push")

PUSH_TIMEOUT_SECONDS = 10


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


def send_push_to_patient(db: Session, patient_id: int, occ: dict) -> bool:
    """Push one occurrence to all of the patient's subscriptions.

    Returns True if at least one browser accepted it. Expired subscriptions
    (HTTP 404 or 410 from the push service) are deleted.
    """
    if not push_is_configured():
        logger.warning("Push skipped: VAPID_PRIVATE_KEY / VAPID_SUBJECT are not set in .env")
        return False

    subs = db.query(PushSubscription).filter_by(patient_id=patient_id).all()
    payload = build_payload(occ)
    # The notification is useless once the reminder is off the screen
    ttl = settings.REMINDER_DISPLAY_MINUTES * 60
    sent = False
    for sub in subs:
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
            sent = True
        except WebPushException as ex:
            code = ex.response.status_code if ex.response is not None else None
            if code in (404, 410):
                # The browser unsubscribed or the subscription expired
                db.delete(sub)
            else:
                logger.warning("Push to subscription %s failed (HTTP %s): %s", sub.id, code, ex)
        except Exception as ex:  # network errors, a bad key file, ...
            logger.warning("Push to subscription %s failed: %s", sub.id, ex)
    db.commit()
    return sent
