"""Fills the database with the fake (synthetic) patient (owner: Member 1).

Run from the backend folder:   python -m scripts.seed
With your own data instead:    python -m scripts.seed --file seed_data.json
(copy scripts/seed_data.example.json to seed_data.json and edit it; it is in .gitignore)

It CLEARS everything first (drops and recreates all tables), so it is also the
fix after any change to models.py. All data here is synthetic.

The patient-facing texts and the approved facts are in Arabic on purpose: the
chatbot answers in the language of the question. English translations are in
the comments.
"""
import argparse
import json
from datetime import date, datetime, time, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app import clock
from app.config import settings
from app.database import engine as default_engine
from app.models import (
    ApprovedFact,
    Base,
    Caregiver,
    Event,
    FamiliarPerson,
    Patient,
)
from app.routers.events import EventIn
from app.services.auth import hash_password

class PersonIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    relation: str = Field(min_length=1, max_length=50)
    note: str | None = None


class PatientIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=100)


class SeedData(BaseModel):
    """The shape of a seed file. Events follow the same rules as POST /events."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    patient: PatientIn
    events: list[EventIn] = []
    people: list[PersonIn] = []
    facts: list[str] = []
    add_test_event: bool = True     # also add the "2 minutes from now" test reminder


def load_seed_file(path: str | Path) -> SeedData:
    """Read and check a seed file. utf-8-sig also accepts files saved by Windows Notepad."""
    raw = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    data = SeedData.model_validate(raw)
    if any(not fact for fact in data.facts):
        raise ValueError("facts must not contain empty texts")
    return data


def build_test_event(patient_id: int, now: datetime) -> "Event":
    """The quick test event: about 2 minutes from now, so reminders can be tested fast.

    Uses the real date too, in case the seed runs just before midnight.
    """
    soon = (now + timedelta(minutes=2)).replace(second=0, microsecond=0)
    return Event(patient_id=patient_id, type="activity", title="تذكير تجريبي", message="ده تذكير تجريبي",  # Test reminder
                 start_date=soon.date(), time_of_day=soon.time(), recurrence="none")


APPROVED_FACTS = [
    "بنته الكبيرة اسمها منى وساكنة في الإسكندرية.",          # His eldest daughter is named Mona and lives in Alexandria.
    "كان بيشتغل مدرس رياضيات لمدة 30 سنة.",                  # He worked as a math teacher for 30 years.
    "بيحب يشرب الشاي بالنعناع بعد العصر.",                   # He likes mint tea in the late afternoon.
    "دكتور القلب بتاعه اسمه د. سامي، وعيادته في وسط البلد.",  # His cardiologist is Dr. Sami, clinic downtown.
    "بيتمشى في النادي كل يوم الصبح.",                        # He walks at the club every morning.
]


def build_events(patient_id: int, today: date, now: datetime) -> list[Event]:
    """The patient's calendar: 3 daily medications, 1 appointment, 1 weekly activity, 1 quick test."""
    def event(**kw) -> Event:
        return Event(patient_id=patient_id, **kw)

    return [
        # --- 3 daily medications at different times ---
        event(type="medication", title="دواء الصبح", message="وقت دواء الصبح",              # Morning medication
              start_date=today, time_of_day=time(8, 0), recurrence="daily"),
        event(type="medication", title="دواء بعد الغدا", message="وقت دواء بعد الغدا",      # Medication after lunch
              start_date=today, time_of_day=time(14, 0), recurrence="daily"),
        event(type="medication", title="دواء الضغط", message="وقت دواء الضغط",              # Blood pressure medication
              start_date=today, time_of_day=time(20, 0), recurrence="daily"),
        # --- a one-time doctor appointment a few days from now ---
        event(type="appointment", title="موعد دكتور القلب",                                   # Cardiologist appointment
              message="النهارده عندك موعد مع دكتور القلب د. سامي",                           # Today you have an appointment with Dr. Sami
              start_date=today + timedelta(days=3), time_of_day=time(11, 0), recurrence="none"),
        # --- a weekly activity: a family visit every Friday (Friday = 4) ---
        event(type="activity", title="زيارة العيلة", message="أحمد جاي يزورك النهارده",       # Family visit: Ahmed is visiting you today
              start_date=today, time_of_day=time(17, 0), recurrence="weekly", days_of_week="4"),
        build_test_event(patient_id, now),
    ]


def run_seed(engine=default_engine, data: SeedData | None = None) -> None:
    """Clear the database and fill it: with the synthetic patient, or with `data` from a seed file."""
    # Start from a clean database
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    now = clock.now()
    today = now.date()

    with Session(engine) as db:
        patient = Patient(id=settings.PATIENT_ID, name=data.patient.name if data else "Hassan Ibrahim")  # synthetic name
        db.add(patient)
        db.flush()

        # One caregiver (id 1). Sign-in works only when CAREGIVER_PASSWORD is set in .env;
        # without it the placeholder below matches no password.
        password_hash = (hash_password(settings.CAREGIVER_PASSWORD)
                         if settings.CAREGIVER_PASSWORD else "NO_PASSWORD_SET")
        db.add(Caregiver(id=1, patient_id=patient.id, username=settings.CAREGIVER_USERNAME,
                         password_hash=password_hash))

        if data is None:
            events = build_events(patient.id, today, now)
            # 3 registered people (the face recognition team will own this table later)
            people = [
                FamiliarPerson(id=1, patient_id=patient.id, name="منى", relation="بنت",        # Mona, daughter
                               note="ساكنة في الإسكندرية"),                                      # lives in Alexandria
                FamiliarPerson(id=2, patient_id=patient.id, name="أحمد", relation="ابن",       # Ahmed, son
                               note="بيزوره كل جمعة"),                                           # visits every Friday
                FamiliarPerson(id=3, patient_id=patient.id, name="الأستاذ سعيد", relation="جار",  # Mr. Saeed, neighbor
                               note="جاره في نفس العمارة"),                                      # lives in the same building
            ]
            facts = APPROVED_FACTS
        else:
            events = [Event(patient_id=patient.id, **e.model_dump()) for e in data.events]
            if data.add_test_event:
                events.append(build_test_event(patient.id, now))
            people = [FamiliarPerson(patient_id=patient.id, **p.model_dump()) for p in data.people]
            facts = data.facts

        db.add_all(events)
        db.add_all(people)
        db.add_all([ApprovedFact(patient_id=patient.id, text=text) for text in facts])

        db.commit()

    print(f"Seed done: 1 patient, 1 caregiver, {len(events)} events, "
          f"{len(people)} familiar people, {len(facts)} approved facts.")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Clear the database and fill it again.")
    parser.add_argument("--file", help="a JSON seed file (see scripts/seed_data.example.json); "
                                       "without it the built-in synthetic patient is used")
    args = parser.parse_args(argv)
    run_seed(data=load_seed_file(args.file) if args.file else None)


if __name__ == "__main__":
    main()
