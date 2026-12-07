"""Reminders shown on the patient view (owner: Member 2).

GET  /reminders/active   the reminders that should be on screen right now
POST /reminders/test     send a test push immediately

/reminders/active does not depend on push at all: the patient view polls it
every 30 seconds, so a reminder still appears full-screen when push fails, and
it disappears on its own when its display time is over (FR-13). Nothing here
records or claims that a medication was taken.
"""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import clock
from app.config import settings
from app.database import get_db
from app.models import PushSubscription
from app.services.push_sender import push_is_configured, send_push_to_patient
from app.services.scheduler import occurrences_in_window

router = APIRouter(prefix="/reminders", tags=["reminders"])


class ActiveReminderOut(BaseModel):
    event_id: int
    type: str
    title: str
    message: str            # the text shown to the patient
    due_at: datetime
    expires_at: datetime    # when the patient view should stop showing it


class TestPushOut(BaseModel):
    sent: bool
    subscriptions: int


@router.get("/active", response_model=list[ActiveReminderOut])
def active_reminders(db: Session = Depends(get_db)):
    """Reminders with due_at <= now < due_at + REMINDER_DISPLAY_MINUTES, oldest first.

    Usually zero or one item. Two can overlap when their times are closer than
    the display time; the patient view then shows the last one (the newest).
    """
    display = timedelta(minutes=settings.REMINDER_DISPLAY_MINUTES)
    items = occurrences_in_window(db, settings.PATIENT_ID, clock.now(), display)
    return [{**occ, "expires_at": occ["due_at"] + display} for occ in items]


@router.post("/test", response_model=TestPushOut)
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
    return {"sent": sent, "subscriptions": count}
