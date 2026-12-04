"""Fills the database with the fake (synthetic) patient (owner: Member 1).

Run from the backend folder:   python -m scripts.seed

It CLEARS everything first (drops and recreates all tables), so it is also the
fix after any change to models.py. All data here is synthetic.

The patient-facing texts and the approved facts are in Arabic on purpose: the
chatbot answers in the language of the question. English translations are in
the comments.
"""
from datetime import date, datetime, time, timedelta

from sqlalchemy.orm import Session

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

    # The quick test event: about 2 minutes from now, so Member 2 can test reminders fast.
    # Uses the real date too, in case the seed runs just before midnight.
    soon = (now + timedelta(minutes=2)).replace(second=0, microsecond=0)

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
        # --- the quick test event (2 minutes after the seed runs) ---
        event(type="activity", title="تذكير تجريبي", message="ده تذكير تجريبي",               # Test reminder
              start_date=soon.date(), time_of_day=soon.time(), recurrence="none"),
    ]


def run_seed(engine=default_engine) -> None:
    # Start from a clean database
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    now = datetime.now()
    today = now.date()

    with Session(engine) as db:
        patient = Patient(id=settings.PATIENT_ID, name="Hassan Ibrahim")    # synthetic name
        db.add(patient)
        db.flush()

        # One caregiver (id 1). There is no login in this phase, so the hash is only a placeholder.
        db.add(Caregiver(id=1, patient_id=patient.id, username="caregiver",
                         password_hash="NO_LOGIN_IN_THIS_PHASE"))

        db.add_all(build_events(patient.id, today, now))

        # 3 registered people (the face recognition team will own this table later)
        db.add_all([
            FamiliarPerson(id=1, patient_id=patient.id, name="منى", relation="بنت",        # Mona, daughter
                           note="ساكنة في الإسكندرية"),                                      # lives in Alexandria
            FamiliarPerson(id=2, patient_id=patient.id, name="أحمد", relation="ابن",       # Ahmed, son
                           note="بيزوره كل جمعة"),                                           # visits every Friday
            FamiliarPerson(id=3, patient_id=patient.id, name="الأستاذ سعيد", relation="جار",  # Mr. Saeed, neighbor
                           note="جاره في نفس العمارة"),                                      # lives in the same building
        ])

        # The 5 approved facts
        db.add_all([ApprovedFact(patient_id=patient.id, text=text) for text in APPROVED_FACTS])

        db.commit()

    print("Seed done: 1 patient, 1 caregiver, 6 events, 3 familiar people, 5 approved facts.")


if __name__ == "__main__":
    run_seed()
