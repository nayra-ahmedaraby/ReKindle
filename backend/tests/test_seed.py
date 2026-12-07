from app import clock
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
        assert timedelta(seconds=0) <= due - clock.now() <= timedelta(minutes=3)

        # and it really shows up in the schedule of its day
        titles = [i["title"] for i in get_occurrences(db, 1, test_event.start_date)]
        assert "تذكير تجريبي" in titles


def test_seed_daily_medications_appear_every_day():
    from datetime import date, timedelta

    with Session(seeded_engine()) as db:
        for offset in range(0, 14):
            day = clock.today() + timedelta(days=offset)
            meds = [i for i in get_occurrences(db, 1, day) if i["type"] == "medication"]
            assert [m["due_at"].strftime("%H:%M") for m in meds] == ["08:00", "14:00", "20:00"]


# ---------- seeding from a file (python -m scripts.seed --file ...) ----------


def _engine():
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool
    return create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)


def _write(tmp_path, content: dict, encoding="utf-8"):
    import json
    path = tmp_path / "seed_data.json"
    path.write_text(json.dumps(content, ensure_ascii=False), encoding=encoding)
    return path


CUSTOM = {
    "patient": {"name": "  Samir Adel  "},
    "events": [
        {"type": "medication", "title": "Vitamin", "message": "Vitamin time",
         "start_date": "2026-12-07", "time_of_day": "09:30", "recurrence": "daily"},
        {"type": "activity", "title": "Walk", "message": "Time for a walk",
         "start_date": "2026-12-07", "time_of_day": "18:00", "recurrence": "weekly", "days_of_week": "4,0"},
    ],
    "people": [{"name": "Laila", "relation": "wife"}],
    "facts": ["He likes chess."],
    "add_test_event": False,
}


def test_example_seed_file_is_valid():
    from pathlib import Path
    from scripts.seed import load_seed_file
    data = load_seed_file(Path(__file__).parent.parent / "scripts" / "seed_data.example.json")
    assert len(data.events) == 3 and data.add_test_event is True


def test_seed_from_file_replaces_the_synthetic_data(tmp_path):
    from datetime import time
    from sqlalchemy.orm import Session
    from app.models import ApprovedFact, Event, FamiliarPerson, Patient
    from scripts.seed import load_seed_file, run_seed

    engine = _engine()
    run_seed(engine)                                              # the synthetic patient first
    run_seed(engine, load_seed_file(_write(tmp_path, CUSTOM, encoding="utf-8-sig")))   # Notepad-style file

    with Session(engine) as db:
        assert db.query(Patient).one().name == "Samir Adel"
        events = db.query(Event).order_by(Event.id).all()
        assert [(e.title, e.time_of_day, e.days_of_week) for e in events] == [
            ("Vitamin", time(9, 30), None), ("Walk", time(18, 0), "0,4"),
        ]
        person = db.query(FamiliarPerson).one()
        assert (person.name, person.relation, person.note) == ("Laila", "wife", None)
        assert [f.text for f in db.query(ApprovedFact)] == ["He likes chess."]


def test_seed_from_file_adds_the_test_event_by_default(tmp_path):
    from sqlalchemy.orm import Session
    from app.models import Event
    from scripts.seed import load_seed_file, run_seed

    content = {k: v for k, v in CUSTOM.items() if k != "add_test_event"}
    engine = _engine()
    run_seed(engine, load_seed_file(_write(tmp_path, content)))
    with Session(engine) as db:
        assert db.query(Event).count() == 3


import pytest


@pytest.mark.parametrize("change", [
    {"patient": {"name": ""}},
    {"events": [{**CUSTOM["events"][0], "type": "surgery"}]},
    {"events": [{**CUSTOM["events"][0], "recurrence": "weekly"}]},          # weekly needs days_of_week
    {"events": [{**CUSTOM["events"][0], "time_of_day": "09:30Z"}]},          # no time zones
    {"people": [{"name": "Laila"}]},
    {"facts": ["  "]},
    {"fcats": ["typo in the key"]},
])
def test_bad_seed_file_is_rejected_before_touching_the_database(tmp_path, change):
    from scripts.seed import load_seed_file
    with pytest.raises(ValueError):
        load_seed_file(_write(tmp_path, {**CUSTOM, **change}))
