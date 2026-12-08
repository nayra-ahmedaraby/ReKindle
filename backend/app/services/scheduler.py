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
from app.config import settings
from app.database import SessionLocal
from app.models import Patient, ReminderLog
from app.services.occurrences import get_occurrences
from app.services.push_sender import push_occurrence

logger = logging.getLogger("rekindle.scheduler")

INTERVAL_SECONDS = 30
GRACE = timedelta(minutes=5)   # if the server was down, send missed reminders only within 5 minutes


# Devices that already got a reminder some other device is still waiting for:
# (event_id, due_at) -> subscription ids. Kept in memory only; the server runs one worker.
_delivered: dict[tuple[int, datetime], set[int]] = {}


def occurrences_in_window(db: Session, patient_id: int, now: datetime, window: timedelta) -> list[dict]:
    """Occurrences with due_at <= now < due_at + window, sorted by time.

    Yesterday is checked too, so a reminder due at 23:58 is still found at 00:01.
    The comparison uses real elapsed time, so it stays right on the two nights a
    year the Cairo clock changes: a reminder in the skipped hour comes one hour
    later (its due_at says so), and one in the repeated hour comes once.
    """
    now_instant = clock.to_instant(now)
    items = []
    for day in (now.date() - timedelta(days=1), now.date()):
        for occ in get_occurrences(db, patient_id, day):
            elapsed = now_instant - clock.to_instant(occ["due_at"])
            if timedelta(0) <= elapsed < window:
                items.append({**occ, "due_at": clock.normalize(occ["due_at"])})
    return sorted(items, key=lambda x: (x["due_at"], x["event_id"]))


def _patient_ids(db: Session) -> list[int]:
    """The configured patient always gets reminders, even if the seed never created its row."""
    return sorted({settings.PATIENT_ID} | {p.id for p in db.query(Patient).all()})


def send_due_reminders(now: datetime | None = None, session_factory=SessionLocal) -> int:
    """Send every reminder that is due and not sent yet. Returns how many were pushed.

    A reminder is "sent" once every subscribed device has it. While a device is
    still failing (or no device is subscribed yet) it is tried again on the next
    runs, only for the devices that miss it, until the grace window ends.
    """
    now = now or clock.now()
    pushed = 0
    db = session_factory()
    try:
        for key in [k for k in _delivered if k[1] < now - timedelta(days=1)]:
            del _delivered[key]
        for patient_id in _patient_ids(db):
            for occ in occurrences_in_window(db, patient_id, now, GRACE):
                key = (occ["event_id"], occ["due_at"])
                log = db.query(ReminderLog).filter_by(event_id=key[0], due_at=key[1]).first()
                if log is not None and log.status == "sent":
                    continue
                already = _delivered.get(key, set()) if log is not None and log.status == "partial" else set()
                delivered, failed = push_occurrence(db, patient_id, occ, skip_ids=already)
                reached = already | delivered
                if log is None:
                    log = ReminderLog(event_id=key[0], due_at=key[1])
                    db.add(log)
                log.sent_at = now
                log.status = "failed" if not reached else ("partial" if failed else "sent")
                try:
                    db.commit()
                except IntegrityError:
                    # Another worker recorded this reminder first (unique event_id + due_at)
                    db.rollback()
                    continue
                if log.status == "partial":
                    _delivered[key] = reached
                else:
                    _delivered.pop(key, None)
                if delivered and not already:
                    pushed += 1
    except Exception:
        logger.exception("The reminder job failed; it will run again in %s seconds", INTERVAL_SECONDS)
        db.rollback()
    finally:
        db.close()
    return pushed


scheduler = BackgroundScheduler()
scheduler.add_job(send_due_reminders, "interval", seconds=INTERVAL_SECONDS, max_instances=1, coalesce=True)
