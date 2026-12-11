"""Reminders shown on the patient view (owner: Member 2).

GET  /reminders/active          the reminders that should be on screen right now
POST /reminders/ack             the patient pressed "Done" on a reminder
GET  /reminders/confirmations   for the caregiver: what was due and when "Done" was pressed
POST /reminders/test     send a test push immediately (caregiver token when AUTH_REQUIRED is true)

/reminders/active does not depend on push at all: the patient view polls it
every 30 seconds, so a reminder still appears full-screen when push fails, and
it disappears on its own when its display time is over (FR-13), or at once when
the patient presses "Done". "Done" is recorded as a confirmation by the patient
with its time; nothing here claims that a medication was really taken.
"""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import clock
from app.config import settings
from app.database import get_db
from app.models import PushSubscription, ReminderAck
from app.routers.auth import require_caregiver
from app.services.push_sender import push_is_configured, push_problem, send_push_to_patient
from app.services.occurrences import get_occurrences
from app.services.scheduler import occurrences_in_window

router = APIRouter(prefix="/reminders", tags=["reminders"])


class ActiveReminderOut(BaseModel):
    event_id: int
    type: str
    title: str
    message: str            # the text shown to the patient
    due_at: datetime
    expires_at: datetime    # when the patient view should stop showing it


ACK_WINDOW = timedelta(hours=24)       # "Done" can be pressed up to a day after the reminder


class AckIn(BaseModel):
    event_id: int
    due_at: datetime


class AckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: int
    due_at: datetime
    done_at: datetime


class ConfirmationOut(BaseModel):
    event_id: int
    type: str
    title: str
    due_at: datetime
    done_at: datetime | None     # null = the patient did not press "Done"


def confirmations_for_day(db: Session, patient_id: int, day: date, now: datetime) -> list[dict]:
    """The day's occurrences that are already due, each with done_at (None when not confirmed)."""
    due = [
        {**occ, "due_at": clock.normalize(occ["due_at"])}
        for occ in get_occurrences(db, patient_id, day)
        if clock.to_instant(occ["due_at"]) <= clock.to_instant(now)
    ]
    if not due:
        return []
    acks = {
        (ack.event_id, ack.due_at): ack.done_at
        for ack in db.query(ReminderAck).filter(ReminderAck.due_at.in_([occ["due_at"] for occ in due]))
    }
    return [
        {"event_id": o["event_id"], "type": o["type"], "title": o["title"], "due_at": o["due_at"],
         "done_at": acks.get((o["event_id"], o["due_at"]))}
        for o in due
    ]


class TestPushOut(BaseModel):
    sent: bool
    subscriptions: int
    # Why nothing was sent: "no_subscription", "key_file_missing" or "send_failed"
    problem: str | None = None


@router.get("/active", response_model=list[ActiveReminderOut])
def active_reminders(db: Session = Depends(get_db)):
    """Reminders with due_at <= now < due_at + REMINDER_DISPLAY_MINUTES, oldest first.

    Usually zero or one item. Two can overlap when their times are closer than
    the display time; the patient view then shows the last one (the newest).
    """
    display = timedelta(minutes=settings.REMINDER_DISPLAY_MINUTES)
    items = occurrences_in_window(db, settings.PATIENT_ID, clock.now(), display)
    done = {
        (ack.event_id, ack.due_at)
        for ack in db.query(ReminderAck).filter(ReminderAck.due_at.in_([occ["due_at"] for occ in items]))
    } if items else set()
    # A reminder the patient pressed "Done" on leaves the screen at once
    return [{**occ, "expires_at": occ["due_at"] + display} for occ in items if (occ["event_id"], occ["due_at"]) not in done]


@router.post("/ack", response_model=AckOut)
def acknowledge_reminder(body: AckIn, db: Session = Depends(get_db)):
    """The patient pressed "Done" on a reminder (the patient view or the notification's button).

    Send the event_id and due_at exactly as /reminders/active or the push payload gave
    them. Pressing twice is fine. Open like the rest of the patient view. It records
    that the patient pressed the button, at what time: not that a medication was taken.
    """
    due_at = body.due_at.replace(second=0, microsecond=0)
    if due_at.tzinfo is not None:
        raise HTTPException(status_code=422, detail="due_at must not include a time zone (all times are Cairo time)")
    now = clock.now()
    elapsed = clock.to_instant(now) - clock.to_instant(due_at)
    if elapsed < timedelta(0):
        raise HTTPException(status_code=422, detail="This reminder is not due yet")
    if elapsed > ACK_WINDOW:
        raise HTTPException(status_code=422, detail="This reminder is too old to confirm")
    days = {due_at.date(), due_at.date() - timedelta(days=1)}
    known = any(
        occ["event_id"] == body.event_id and due_at in (occ["due_at"], clock.normalize(occ["due_at"]))
        for day in days for occ in get_occurrences(db, settings.PATIENT_ID, day)
    )
    if not known:
        raise HTTPException(status_code=404, detail="No reminder of this event at that time")

    ack = db.query(ReminderAck).filter_by(event_id=body.event_id, due_at=due_at).first()
    if ack is None:
        ack = ReminderAck(event_id=body.event_id, due_at=due_at, done_at=now.replace(microsecond=0))
        db.add(ack)
        try:
            db.commit()
        except IntegrityError:               # pressed twice at the same moment
            db.rollback()
            ack = db.query(ReminderAck).filter_by(event_id=body.event_id, due_at=due_at).one()
    return ack


@router.get("/confirmations", response_model=list[ConfirmationOut], dependencies=[Depends(require_caregiver)])
def confirmations(day: date | None = None, db: Session = Depends(get_db)):
    """For the caregiver: the day's reminders that are already due, with when "Done" was pressed (or null)."""
    return confirmations_for_day(db, settings.PATIENT_ID, day or clock.today(), clock.now())


@router.post("/test", response_model=TestPushOut, dependencies=[Depends(require_caregiver)])
def send_test_push(db: Session = Depends(get_db)):
    """Push a test notification to the patient's browsers right now."""
    if not push_is_configured():
        raise HTTPException(status_code=503, detail="VAPID keys are not configured in .env")
    occ = {
        "event_id": None,
        "type": "test",
        "title": "Rekindle",
        "message": "ده تذكير تجريبي",      # This is a test reminder
        "due_at": clock.now().replace(microsecond=0),
    }
    sent = send_push_to_patient(db, settings.PATIENT_ID, occ)
    # Counted after sending, because expired subscriptions were just removed
    count = db.query(PushSubscription).filter_by(patient_id=settings.PATIENT_ID).count()
    problem = None
    if not sent:
        if count == 0:
            problem = "no_subscription"
        elif "key file" in (push_problem() or ""):
            problem = "key_file_missing"
        else:
            problem = "send_failed"
    return {"sent": sent, "subscriptions": count, "problem": problem}
