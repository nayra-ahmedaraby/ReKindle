"""Calendar logic shared by the whole backend (owner: Member 1).

An Event is a RULE (for example "every day at 20:00"), not a single moment.
This module answers two questions:
  - occurs_on():       does this rule apply on a given day?
  - get_occurrences(): what exactly happens on a given day, sorted by time?

The scheduler (reminders), /reminders/active and the chatbot retrieval all call
get_occurrences(), so everyone sees the same schedule.

All times are Cairo time with no conversions (the server machine must be set to
Cairo time).
"""
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.models import Event


def occurs_on(event: Event, day: date) -> bool:
    """Does this event happen on this day?"""
    if not event.is_active or day < event.start_date:
        return False
    if event.end_date and day > event.end_date:
        return False
    if event.recurrence == "none":
        return day == event.start_date
    if event.recurrence == "daily":
        return True
    if event.recurrence == "weekly":
        days = {int(d) for d in (event.days_of_week or "").split(",") if d}
        return day.weekday() in days      # Monday = 0 ... Sunday = 6
    return False


def get_occurrences(db: Session, patient_id: int, day: date) -> list[dict]:
    """All of the patient's occurrences on a given day, sorted by time."""
    events = db.query(Event).filter(Event.patient_id == patient_id, Event.is_active.is_(True)).all()
    items = [
        {
            "event_id": e.id,
            "type": e.type,
            "title": e.title,
            "message": e.message,
            "due_at": datetime.combine(day, e.time_of_day),
        }
        for e in events
        if occurs_on(e, day)
    ]
    # Same time -> keep a stable, predictable order by event id
    return sorted(items, key=lambda x: (x["due_at"], x["event_id"]))
