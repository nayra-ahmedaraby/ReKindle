from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.models import ApprovedFact, Caregiver, Event, FamiliarPerson, Patient
from app.services.occurrences import get_occurrences
from scripts.seed import run_seed


def seeded_engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    run_seed(engine)
    return engine


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_seed_creates_the_expected_data():
    with Session(seeded_engine()) as db:
        assert count(db, Patient) == 1
        assert count(db, Caregiver) == 1
        assert count(db, FamiliarPerson) == 3
        assert count(db, ApprovedFact) == 5
        assert count(db, Event) == 6

        events = db.scalars(select(Event)).all()
        assert sum(e.type == "medication" and e.recurrence == "daily" for e in events) == 3
        assert sum(e.type == "appointment" and e.recurrence == "none" for e in events) == 1
        assert sum(e.recurrence == "weekly" and e.days_of_week == "4" for e in events) == 1


def test_seed_can_run_twice_without_duplicates():
    engine = seeded_engine()
    run_seed(engine)
    with Session(engine) as db:
        assert count(db, Patient) == 1
        assert count(db, Event) == 6
        assert count(db, ApprovedFact) == 5


def test_seed_quick_test_event_is_due_in_about_two_minutes():
    from datetime import datetime, timedelta

    with Session(seeded_engine()) as db:
        test_event = db.scalars(select(Event).where(Event.title == "تذكير تجريبي")).one()
        due = datetime.combine(test_event.start_date, test_event.time_of_day)
        assert timedelta(seconds=0) <= due - datetime.now() <= timedelta(minutes=3)

        # and it really shows up in the schedule of its day
        titles = [i["title"] for i in get_occurrences(db, 1, test_event.start_date)]
        assert "تذكير تجريبي" in titles


def test_seed_daily_medications_appear_every_day():
    from datetime import date, timedelta

    with Session(seeded_engine()) as db:
        for offset in range(0, 14):
            day = date.today() + timedelta(days=offset)
            meds = [i for i in get_occurrences(db, 1, day) if i["type"] == "medication"]
            assert [m["due_at"].strftime("%H:%M") for m in meds] == ["08:00", "14:00", "20:00"]
