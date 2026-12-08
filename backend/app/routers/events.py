"""Event CRUD for the caregiver (owner: Member 1).

POST   /events        add an event or medication
GET    /events        all active events
PUT    /events/{id}   edit (send the full event again)
DELETE /events/{id}   soft delete (is_active = false)
"""
from datetime import date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app import clock
from app.config import settings
from app.database import get_db
from app.models import Event

router = APIRouter(prefix="/events", tags=["events"])

# Only these values are allowed. Anything else is rejected with a 422 error.
EventType = Literal["appointment", "medication", "activity"]
Recurrence = Literal["none", "daily", "weekly"]


class EventIn(BaseModel):
    """The body of POST /events and PUT /events/{id}."""

    model_config = ConfigDict(str_strip_whitespace=True)

    type: EventType
    title: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=200)   # the text shown to the patient
    start_date: date
    time_of_day: time
    recurrence: Recurrence = "none"
    days_of_week: str | None = None                       # weekly only, for example "0,2,4" (Monday = 0)
    end_date: date | None = None

    @field_validator("time_of_day")
    @classmethod
    def clean_time(cls, v: time) -> time:
        if v.tzinfo is not None:
            raise ValueError("time_of_day must not include a time zone (all times are Cairo time)")
        # Reminders work at minute precision, so drop seconds
        return v.replace(second=0, microsecond=0)

    @field_validator("days_of_week")
    @classmethod
    def clean_days(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        try:
            days = {int(part) for part in v.split(",") if part.strip()}
        except ValueError:
            raise ValueError('days_of_week must look like "0,2,4" (Monday = 0 ... Sunday = 6)')
        if not days or any(d < 0 or d > 6 for d in days):
            raise ValueError("days_of_week values must be between 0 (Monday) and 6 (Sunday)")
        return ",".join(str(d) for d in sorted(days))      # "4,0,0" -> "0,4"

    @model_validator(mode="after")
    def check_rules(self):
        if self.recurrence == "weekly" and not self.days_of_week:
            raise ValueError("days_of_week is required when recurrence is weekly")
        if self.recurrence != "weekly":
            self.days_of_week = None                       # only meaningful for weekly events
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        if self.recurrence == "weekly" and self.end_date:
            wanted = {int(d) for d in self.days_of_week.split(",")}
            span = min((self.end_date - self.start_date).days, 6)
            if not any((self.start_date + timedelta(days=i)).weekday() in wanted for i in range(span + 1)):
                raise ValueError("none of days_of_week falls between start_date and end_date")
        return self

    def last_moment(self) -> datetime | None:
        """When the event happens for the last time, or None if it repeats with no end."""
        if self.recurrence == "none":
            return datetime.combine(self.start_date, self.time_of_day)
        if self.end_date:
            return datetime.combine(self.end_date, self.time_of_day)
        return None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    patient_id: int
    type: str
    title: str
    message: str
    start_date: date
    time_of_day: time
    recurrence: str
    days_of_week: str | None
    end_date: date | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


def _now() -> datetime:
    return clock.now()


def _get_active_event(db: Session, event_id: int) -> Event:
    """Find an active event of the patient, or answer 404 (a deleted event counts as missing)."""
    event = (
        db.query(Event)
        .filter(Event.id == event_id, Event.patient_id == settings.PATIENT_ID, Event.is_active.is_(True))
        .first()
    )
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return event


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(body: EventIn, db: Session = Depends(get_db)):
    last = body.last_moment()
    if last is not None and clock.to_instant(last) <= clock.to_instant(_now()):
        raise HTTPException(status_code=422, detail="This event is already over: its last time is in the past")
    event = Event(patient_id=settings.PATIENT_ID, **body.model_dump())
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


@router.get("", response_model=list[EventOut])
def list_events(db: Session = Depends(get_db)):
    return (
        db.query(Event)
        .filter(Event.patient_id == settings.PATIENT_ID, Event.is_active.is_(True))
        .order_by(Event.start_date, Event.time_of_day, Event.id)
        .all()
    )


@router.put("/{event_id}", response_model=EventOut)
def update_event(event_id: int, body: EventIn, db: Session = Depends(get_db)):
    event = _get_active_event(db, event_id)
    for field, value in body.model_dump().items():
        setattr(event, field, value)
    db.commit()
    db.refresh(event)
    return event


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(event_id: int, db: Session = Depends(get_db)):
    """Soft delete: the row stays in the database with is_active = false."""
    event = _get_active_event(db, event_id)
    event.is_active = False
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
