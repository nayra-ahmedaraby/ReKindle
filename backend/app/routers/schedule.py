"""The daily schedule (owner: Member 1).

GET /schedule/today             today's schedule, sorted by time (patient view)
GET /schedule?date=2026-12-05   the schedule for a given day (caregiver)
"""
from datetime import date, datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import clock
from app.config import settings
from app.database import get_db
from app.routers.auth import require_caregiver
from app.services.occurrences import get_occurrences

router = APIRouter(prefix="/schedule", tags=["schedule"])


class OccurrenceOut(BaseModel):
    event_id: int
    type: str
    title: str
    message: str
    due_at: datetime


@router.get("/today", response_model=list[OccurrenceOut])
def schedule_today(db: Session = Depends(get_db)):
    return get_occurrences(db, settings.PATIENT_ID, clock.today())


@router.get("", response_model=list[OccurrenceOut], dependencies=[Depends(require_caregiver)])
def schedule_for_day(
    day: date = Query(alias="date", description="The day to show, as YYYY-MM-DD"),
    db: Session = Depends(get_db),
):
    return get_occurrences(db, settings.PATIENT_ID, day)
