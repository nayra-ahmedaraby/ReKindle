"""The reminder job (owner: Member 2).

Every 30 seconds send_due_reminders() looks at the occurrences from
get_occurrences() (Member 1), pushes the ones that are due and records each
one in reminder_log so it is never sent twice.

All times are Cairo time (see app/clock.py). Run the server with a single
worker, otherwise the job runs once per worker.
"""
import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clock
from app.database import SessionLocal
from app.models import Patient, ReminderLog
from app.services.occurrences import get_occurrences
from app.services.push_sender import send_push_to_patient

logger = logging.getLogger("rekindle.scheduler")

INTERVAL_SECONDS = 30
GRACE = timedelta(minutes=5)   # if the server was down, send missed reminders only within 5 minutes


def occurrences_in_window(db: Session, patient_id: int, now: datetime, window: timedelta) -> list[dict]:
    """Occurrences with due_at <= now < due_at + window, sorted by time.

    Yesterday is checked too, so a reminder due at 23:58 is still found at 00:01.
    """
    items = []
    for day in (now.date() - timedelta(days=1), now.date()):
        for occ in get_occurrences(db, patient_id, day):
            if occ["due_at"] <= now < occ["due_at"] + window:
                items.append(occ)
    return items


def send_due_reminders(now: datetime | None = None, session_factory=SessionLocal) -> int:
    """Send every reminder that is due and not sent yet. Returns how many were pushed.

    A reminder whose push failed (for example the patient's browser was not
    subscribed yet) is tried again on the next runs, until the grace window ends.
    """
    now = now or clock.now()
    pushed = 0
    db = session_factory()
    try:
        for patient in db.query(Patient).all():
            for occ in occurrences_in_window(db, patient.id, now, GRACE):
                log = db.query(ReminderLog).filter_by(
                    event_id=occ["event_id"], due_at=occ["due_at"]
                ).first()
                if log is not None and log.status == "sent":
                    continue
                ok = send_push_to_patient(db, patient.id, occ)
                if log is None:
                    log = ReminderLog(event_id=occ["event_id"], due_at=occ["due_at"])
                    db.add(log)
                log.sent_at = now
                log.status = "sent" if ok else "failed"
                try:
                    db.commit()
                except IntegrityError:
                    # Another worker recorded this reminder first (unique event_id + due_at)
                    db.rollback()
                    continue
                if ok:
                    pushed += 1
    except Exception:
        logger.exception("The reminder job failed; it will run again in %s seconds", INTERVAL_SECONDS)
        db.rollback()
    finally:
        db.close()
    return pushed


scheduler = BackgroundScheduler()
scheduler.add_job(send_due_reminders, "interval", seconds=INTERVAL_SECONDS, max_instances=1, coalesce=True)
