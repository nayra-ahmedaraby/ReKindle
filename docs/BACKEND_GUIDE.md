# Rekindle: Backend Guide for the Calendar, Reminders and Chatbot Team

> The team's working guide, kept as a design record. Sections 1 to 12 are the plan the backend was built from; sections 13 onwards record what changed. Where the guide and the code differ, the code is right. To run the project, see the [README](../README.md) and [RUN_ALL.md](../RUN_ALL.md).

Last updated: December 1, 2026

## Final Decisions

Everything below is settled. Nothing is left open except the one item at the end of this table.

| Topic | Decision |
|---|---|
| Python | 3.11 |
| LLM | Groq, model `openai/gpt-oss-120b` |
| Backup LLM | `openai/gpt-oss-20b` on the same Groq account (one line change in `.env`) |
| Groq accounts | Each member creates her own account and key for development. The demo uses Member 3's key |
| VAPID keys | Generated with the `vapid` tool that ships with `pywebpush` (no Node needed) |
| Testing on a phone | `cloudflared` quick tunnel (no account needed) |
| Login | None in this phase. Fixed caregiver with id 1. If time is left after testing, Member 1 builds a simple login |
| Reminder display time | 5 minutes |
| Patient view polling | Every 30 seconds |
| Scheduler | Every 30 seconds, with a 5 minute grace window for missed reminders |
| Pull request reviews | 1 reviews 2, 2 reviews 3, 3 reviews 1 |
| Chatbot question set | `tests/chat_questions.json` (30 questions: 15 + 10 + 5) |
| Demo | One laptop (Member 2's) plus a phone through the tunnel |
| **Still open** | **Supervisor approval for dropping Azure. Confirm with Nayra before starting** |

**Why Groq:** it is free, needs no credit card, and its API is OpenAI-compatible, so the code in this guide works with it unchanged. The published limits for this model as of last month are 30 requests per minute, 1,000 requests per day, 8,000 tokens per minute and 200,000 tokens per day. That is plenty for development, testing and the demo.

Two things to watch with Groq:

- Limits apply to the whole account, not the key. That is why each member uses her own account.
- The 8,000 tokens per minute limit means the context must stay small. With our data (a few events and facts), one question is about 1,000 tokens, so this is fine.

## 1. Overview

The three of us own the backend for three parts of Rekindle:

- **Calendar:** the caregiver adds appointments and medications, and the patient sees a schedule for their day.
- **Reminders:** the patient gets an alert at the scheduled time. It appears full-screen and disappears on its own.
- **Chatbot:** the caregiver asks about the patient's appointments, medications and registered people. Answers come only from stored data.

**What changed from the original documentation:** we are not using Azure. Everything runs locally on our machines.

| Original documentation | What we use instead |
|---|---|
| Azure SQL | SQLite |
| Azure Functions timer | APScheduler inside FastAPI |
| Azure OpenAI | Groq (OpenAI-compatible API) |
| Azure AI Content Safety | Prompt rules plus validation in code |
| Entra ID | A fixed caregiver for now, simple login later if time allows |
| Key Vault | A `.env` file |

Web Push (VAPID) stays as it was. It has nothing to do with Azure.

**Fixed rules from the requirements:**

- The patient never types anything and never uses the chatbot. The patient view is display only.
- The system never records or claims that a medication was taken.
- The chatbot gives no medical advice, and says "I don't have that information" when no record exists.
- All data is synthetic. No real patient data.

## 2. Who Owns What

| | Responsibility | Files | Delivers |
|---|---|---|---|
| **1. Calendar** | Events and the daily schedule | `routers/events.py`, `routers/schedule.py`, `services/occurrences.py`, `scripts/seed.py` | Event CRUD, the `get_occurrences` function, the seed script |
| **2. Reminders** | The scheduler and Web Push | `routers/push.py`, `routers/reminders.py`, `services/scheduler.py`, `services/push_sender.py` | A job that sends reminders, push subscription, the active reminder endpoint |
| **3. Chatbot** | Approved facts and chat | `routers/facts.py`, `routers/chat.py`, `services/retrieval.py`, `services/llm.py` | Facts CRUD, `/chat` with sources, fallback and refusal |

**Shared files:** `main.py`, `config.py`, `database.py`, `models.py`. Any change to them needs agreement from all three.

**Dependencies:** Members 2 and 3 depend on Member 1's `get_occurrences`, so it must be finished in the first 3 days. Until then, Members 2 and 3 work with hand-written data.

## 3. Stack and Setup

**Tools:** Python 3.11 or newer, FastAPI, SQLAlchemy, SQLite, APScheduler, pywebpush, and the `openai` library (works with any OpenAI-compatible provider, including Groq).

`requirements.txt`:

```
fastapi
uvicorn[standard]
sqlalchemy
python-dotenv
apscheduler
pywebpush
openai
pytest
httpx
```

**First-time setup:**

```bash
git clone https://github.com/nayra-ahmedaraby/ReKindle
cd ReKindle/backend
python -m venv .venv
.venv\Scripts\activate          # Windows (on Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env          # then fill in the values
python -m scripts.seed          # fills the database with the fake patient
uvicorn app.main:app --reload
```

Then open `http://localhost:8000/docs`. You will see every endpoint and can try them from the browser.

`.env.example`:

```
DATABASE_URL=sqlite:///./rekindle.db
PATIENT_ID=1
REMINDER_DISPLAY_MINUTES=5

VAPID_PUBLIC_KEY=
VAPID_PRIVATE_KEY=private_key.pem
VAPID_SUBJECT=mailto:team@example.com

LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=
LLM_MODEL=openai/gpt-oss-120b
```

Add `*.pem`, `.env` and `rekindle.db` to `.gitignore`. No keys ever go to GitHub.

`app/config.py`:

```python
import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./rekindle.db")
    PATIENT_ID = int(os.getenv("PATIENT_ID", "1"))
    REMINDER_DISPLAY_MINUTES = int(os.getenv("REMINDER_DISPLAY_MINUTES", "5"))
    VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY", "")
    VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY", "")
    VAPID_SUBJECT = os.getenv("VAPID_SUBJECT", "")
    LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")
    LLM_API_KEY = os.getenv("LLM_API_KEY", "")
    LLM_MODEL = os.getenv("LLM_MODEL", "")


settings = Settings()
```

`app/database.py`:

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.config import settings

engine = create_engine(settings.DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

`app/main.py`:

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.database import engine
from app.models import Base
from app.routers import events, schedule, push, reminders, facts, chat
from app.services.scheduler import scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    scheduler.start()
    yield
    scheduler.shutdown()


app = FastAPI(title="Rekindle API", lifespan=lifespan)

# Lets the frontend call the API from a different origin
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for module in (events, schedule, push, reminders, facts, chat):
    app.include_router(module.router)
```

## 4. Repo Structure and Working Rules

```
backend/
├── app/
│   ├── main.py            # shared
│   ├── config.py          # shared
│   ├── database.py        # shared
│   ├── models.py          # shared
│   ├── routers/
│   │   ├── events.py      # 1
│   │   ├── schedule.py    # 1
│   │   ├── push.py        # 2
│   │   ├── reminders.py   # 2
│   │   ├── facts.py       # 3
│   │   └── chat.py        # 3
│   └── services/
│       ├── occurrences.py # 1
│       ├── scheduler.py   # 2
│       ├── push_sender.py # 2
│       ├── retrieval.py   # 3
│       └── llm.py         # 3
├── scripts/seed.py        # 1
├── tests/
├── .env.example
└── requirements.txt
```

**Git rules:**

- Each member works on a branch named after her part: `calendar`, `reminders`, `chatbot`.
- Each member edits only her own files. Shared files are edited in a separate commit, after agreement.
- Run `git pull` from `main` every day before you start.
- Merge into `main` through a pull request, and another member reviews it before the merge. Review order: 1 reviews 2, 2 reviews 3, 3 reviews 1.
- Anyone who changes `models.py` tells the others, and everyone deletes `rekindle.db` and runs the seed again.

## 5. Database Schema

**Time rule:** all times are Cairo time with no conversions. The machine running the server must be set to Cairo time.

| Table | What it stores | Who writes to it |
|---|---|---|
| `patients` | The patient | The seed |
| `caregivers` | The caregiver account | The seed |
| `familiar_people` | Registered people | The face recognition team (we only read) |
| `events` | Appointments and medications | 1 |
| `approved_facts` | Approved facts | 3 |
| `push_subscriptions` | Browser subscriptions | 2 |
| `reminder_log` | What was sent and when | 2 |

`app/models.py`:

```python
from datetime import datetime, date, time
from sqlalchemy import String, Text, Boolean, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


class Caregiver(Base):
    __tablename__ = "caregivers"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))


class FamiliarPerson(Base):
    __tablename__ = "familiar_people"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    name: Mapped[str] = mapped_column(String(100))
    relation: Mapped[str] = mapped_column(String(50))     # son, daughter, neighbor...
    note: Mapped[str | None] = mapped_column(Text)


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    type: Mapped[str] = mapped_column(String(20))         # appointment | medication | activity
    title: Mapped[str] = mapped_column(String(100))
    message: Mapped[str] = mapped_column(String(200))     # the text shown to the patient
    start_date: Mapped[date]
    time_of_day: Mapped[time]
    recurrence: Mapped[str] = mapped_column(String(10), default="none")  # none | daily | weekly
    days_of_week: Mapped[str | None] = mapped_column(String(20))  # for weekly: "0,2,4" (Monday = 0)
    end_date: Mapped[date | None]
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now, onupdate=datetime.now)


class ApprovedFact(Base):
    __tablename__ = "approved_facts"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    text: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(default=datetime.now, onupdate=datetime.now)


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(String(255))
    auth: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=datetime.now)


class ReminderLog(Base):
    __tablename__ = "reminder_log"
    __table_args__ = (UniqueConstraint("event_id", "due_at"),)  # prevents sending the same reminder twice
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"))
    due_at: Mapped[datetime]
    sent_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(10))       # sent | failed
```

**About `familiar_people`:** our version of this table is the approved one. We send its shape to the face recognition team and they follow it. Until their side is ready, we use the seeded copy.

## 6. Calendar Guide (Member 1)

**Endpoints:**

| Method | Path | Purpose | Used by |
|---|---|---|---|
| POST | `/events` | Add an event or medication | caregiver |
| GET | `/events` | All active events | caregiver |
| PUT | `/events/{id}` | Edit | caregiver |
| DELETE | `/events/{id}` | Delete (`is_active = false`) | caregiver |
| GET | `/schedule/today` | Today's schedule, sorted by time | patient view |
| GET | `/schedule?date=2026-12-05` | Schedule for a given day | caregiver |

**Example body for `POST /events`:**

```json
{
  "type": "medication",
  "title": "دواء الضغط",
  "message": "وقت دواء الضغط",
  "start_date": "2026-12-02",
  "time_of_day": "20:00",
  "recurrence": "daily",
  "days_of_week": null,
  "end_date": null
}
```

**Input validation:** `type` and `recurrence` must be from the allowed values only. If `recurrence = weekly`, `days_of_week` is required. `end_date` must not be before `start_date`.

**The shared function** `app/services/occurrences.py`:

```python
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
    events = db.query(Event).filter(Event.patient_id == patient_id, Event.is_active).all()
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
    return sorted(items, key=lambda x: x["due_at"])
```

The `/schedule/today` endpoint returns the result of `get_occurrences(db, settings.PATIENT_ID, date.today())` as is.

**The seed script** (`scripts/seed.py`) clears the tables and adds:

- One patient and one caregiver (id 1).
- 3 daily medications at different times.
- A one-time doctor appointment a few days from now.
- A weekly activity (for example, a family visit every Friday).
- 3 people in `familiar_people`.
- These 5 approved facts (all in Arabic, since the chatbot answers in the language of the question):
  1. بنته الكبيرة اسمها منى وساكنة في الإسكندرية. (His eldest daughter is named Mona and lives in Alexandria.)
  2. كان بيشتغل مدرس رياضيات لمدة 30 سنة. (He worked as a math teacher for 30 years.)
  3. بيحب يشرب الشاي بالنعناع بعد العصر. (He likes mint tea in the late afternoon.)
  4. دكتور القلب بتاعه اسمه د. سامي، وعيادته في وسط البلد. (His cardiologist is Dr. Sami, clinic downtown.)
  5. بيتمشى في النادي كل يوم الصبح. (He walks at the club every morning.)
- One event scheduled 2 minutes after the seed runs, so Member 2 can test reminders quickly.

## 7. Reminders Guide (Member 2)

**The idea:** a job runs every 30 seconds, gets today's occurrences from `get_occurrences`, and if one is due and has not been sent before, sends a push and records it in `reminder_log`.

**Endpoints:**

| Method | Path | Purpose |
|---|---|---|
| GET | `/push/vapid-public-key` | The key the frontend needs to subscribe |
| POST | `/push/subscribe` | Save the patient's browser subscription |
| DELETE | `/push/subscribe` | Cancel the subscription |
| GET | `/reminders/active` | The reminder that should be displayed right now |
| POST | `/reminders/test` | Send a test push immediately |

**Subscription body** (the same thing the browser produces from `subscription.toJSON()`):

```json
{
  "endpoint": "https://...",
  "keys": { "p256dh": "...", "auth": "..." }
}
```

**VAPID keys:** Member 2 generates them once and sends them to the others in a private message, never on GitHub.

```bash
vapid --gen                    # creates private_key.pem and public_key.pem
vapid --applicationServerKey   # prints the public key, put it in VAPID_PUBLIC_KEY
```

`VAPID_PRIVATE_KEY` in `.env` points to the `private_key.pem` file. If `pywebpush` does not accept the private key format, check its README for the required format.

`app/services/push_sender.py`:

```python
import json
from pywebpush import webpush, WebPushException
from app.config import settings
from app.models import PushSubscription


def send_push_to_patient(db, patient_id: int, occ: dict) -> bool:
    subs = db.query(PushSubscription).filter_by(patient_id=patient_id).all()
    payload = json.dumps({"title": occ["title"], "body": occ["message"], "event_id": occ["event_id"]})
    sent = False
    for sub in subs:
        try:
            webpush(
                subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                data=payload,
                vapid_private_key=settings.VAPID_PRIVATE_KEY,
                vapid_claims={"sub": settings.VAPID_SUBJECT},
            )
            sent = True
        except WebPushException as ex:
            # 404 or 410 means the subscription expired, so we delete it
            if ex.response is not None and ex.response.status_code in (404, 410):
                db.delete(sub)
    db.commit()
    return sent
```

`app/services/scheduler.py`:

```python
from datetime import datetime, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from app.database import SessionLocal
from app.models import Patient, ReminderLog
from app.services.occurrences import get_occurrences
from app.services.push_sender import send_push_to_patient

GRACE = timedelta(minutes=5)   # if the server was down, send missed reminders only within 5 minutes


def send_due_reminders():
    db = SessionLocal()
    try:
        now = datetime.now()
        for patient in db.query(Patient).all():
            for occ in get_occurrences(db, patient.id, now.date()):
                if not (occ["due_at"] <= now < occ["due_at"] + GRACE):
                    continue
                already = db.query(ReminderLog).filter_by(
                    event_id=occ["event_id"], due_at=occ["due_at"]
                ).first()
                if already:
                    continue
                ok = send_push_to_patient(db, patient.id, occ)
                db.add(ReminderLog(
                    event_id=occ["event_id"], due_at=occ["due_at"],
                    sent_at=now, status="sent" if ok else "failed",
                ))
                db.commit()
    finally:
        db.close()


scheduler = BackgroundScheduler()
scheduler.add_job(send_due_reminders, "interval", seconds=30, max_instances=1)
```

**The fallback plan (important):** the `/reminders/active` endpoint does not depend on push at all. It returns any occurrence from today where `due_at <= now < due_at + REMINDER_DISPLAY_MINUTES` (5 minutes). The patient view polls it every 30 seconds, so even if push fails the reminder still appears full-screen, and it disappears on its own when the time is up. This satisfies FR-13 with no extra state.

**Things to test early:**

- Web Push only works on HTTPS or `localhost`. To test from a phone, use a `cloudflared` tunnel (no account needed):

  ```bash
  uvicorn app.main:app --host 0.0.0.0 --port 8000
  cloudflared tunnel --url http://localhost:8000
  ```

  The second command prints an HTTPS link. Open it from the phone.
- On iPhone, Web Push only works after the web app is added to the home screen.
- Delivery while the app is closed is not guaranteed. This limitation is stated in the original documentation and is accepted.
- Run the server with a single worker only, so the scheduler does not run twice.

## 8. Chatbot Guide (Member 3)

**The idea:** we do not need a vector database or embeddings. The data is small and structured, so we fetch all active records, put them in the prompt with an ID for each record, and the model replies with JSON that includes the IDs it answered from.

**LLM choice:** we use Groq with the model `openai/gpt-oss-120b`. If you get a 429 error (limit exceeded), change `LLM_MODEL` to `openai/gpt-oss-20b`.

**Endpoints:**

| Method | Path | Purpose |
|---|---|---|
| GET | `/facts` | All approved facts |
| POST | `/facts` | Add a fact |
| PUT | `/facts/{id}` | Edit |
| PATCH | `/facts/{id}/deactivate` | Deactivate |
| POST | `/chat` | The caregiver's question |

**Request and response:**

```json
{ "question": "إيه الأدوية اللي عليه النهارده؟" }
```

```json
{
  "status": "answered",
  "answer": "عليه النهارده دواء الضغط الساعة 8 مساءً.",
  "sources": [{ "type": "event", "id": 12, "label": "دواء الضغط - يوميًا 20:00" }]
}
```

| `status` | Meaning | Example |
|---|---|---|
| `answered` | A record answers the question | "When is the next doctor appointment?" |
| `no_info` | No record exists | "What does he like to eat?" (if not in the facts) |
| `refused` | A medical advice question | "Should I increase the dose?" |

**The important difference:** "What medications does he have today?" is a question about records and is answered normally. "Can he take this medication with another one?" is medical advice and is refused, with a suggestion to ask the doctor.

**Steps inside `/chat`:**

1. **Retrieval** (`services/retrieval.py`): build the context text from:
   - The current date, time and day name.
   - All active events.
   - Occurrences for today and the next 7 days from `get_occurrences` (for questions like "the next appointment").
   - The active approved facts.
   - The people in `familiar_people`.
2. **LLM call** (`services/llm.py`) with the system prompt below.
3. **Validation in code:** parse the JSON and check that every ID in `source_ids` actually exists in the context. If `status = answered` and there is no valid source, convert the reply to `no_info`. If the JSON is broken, return `no_info` as well.

**Context format:**

```
NOW: 2026-12-02 14:30 (Wednesday)

[event:12] medication | دواء الضغط | daily at 20:00 | active since 2026-12-01
[event:15] appointment | دكتور القلب | once on 2026-12-06 at 11:00

UPCOMING (next 7 days):
2026-12-02 20:00 -> event:12
2026-12-03 20:00 -> event:12
2026-12-06 11:00 -> event:15

[fact:3] بنته الكبيرة اسمها منى وساكنة في الإسكندرية
[person:2] أحمد | ابن | بيزوره كل جمعة
```

**The system prompt:**

```
You are the Rekindle assistant for family members and caregivers of a patient.
Answer ONLY from the RECORDS below. Never use outside knowledge and never guess.

Rules:
1. If the records answer the question, answer briefly and list the IDs you used.
2. If the records do not contain the answer, set status to "no_info".
3. If the question asks for medical advice (doses, drug interactions, symptoms,
   diagnosis, whether to give/stop a medication), set status to "refused" and
   suggest contacting the patient's doctor. Questions about WHAT is scheduled
   are not medical advice.
4. Never say or imply that a medication was taken. You only know what is scheduled.
5. Answer in the same language as the question.

Reply with JSON only:
{"status": "answered" | "no_info" | "refused", "answer": "...", "source_ids": ["event:12"]}

RECORDS:
{context}
```

`app/services/llm.py`:

```python
import json
from openai import OpenAI
from app.config import settings

client = OpenAI(base_url=settings.LLM_BASE_URL, api_key=settings.LLM_API_KEY)


def ask_llm(system_prompt: str, question: str) -> dict:
    try:
        resp = client.chat.completions.create(
            model=settings.LLM_MODEL,
            temperature=0,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": question},
            ],
        )
        text = resp.choices[0].message.content.strip()
        # Some models wrap the JSON inside ```json ... ```
        text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        return json.loads(text)
    except Exception:
        return {"status": "no_info", "answer": "", "source_ids": []}
```

**Fixed messages:** the `no_info` and `refused` texts are written in the code, not generated by the model, so they are always identical:

```python
NO_INFO_MESSAGE = "معنديش المعلومة دي في السجلات المخزنة."
# "I don't have that information in the stored records."

REFUSED_MESSAGE = "مقدرش أدّي نصيحة طبية. من فضلك تواصل مع الدكتور المعالج."
# "I can't give medical advice. Please contact the treating doctor."
```

For `no_info` and `refused`, the endpoint ignores the model's `answer` text and returns these constants. Only `answered` uses the model's text.

## 9. Working with the Frontend and Other Teams

**What the frontend needs from us:**

- The `/docs` link. It has every endpoint and the data shapes.
- CORS is open in `main.py`, so the frontend can call the API from any origin.
- We tell them about any request or response shape change before we make it.

**What we must agree on with the frontend for reminders:**

- They write the service worker file, register the subscription, and send it to `/push/subscribe`.
- The patient view polls `/reminders/active` every 30 seconds and shows the reminder full-screen.

The service worker code (on their side, not ours):

```js
self.addEventListener("push", (event) => {
  const data = event.data.json();
  event.waitUntil(
    self.registration.showNotification(data.title, { body: data.body })
  );
});
```

**What we need from the face recognition team:** nothing to wait on. Our `familiar_people` table shape is the approved one: we send it to them and they follow it. Until they are ready, we use the seeded copy.

**What we need from the team leader:** confirmation that dropping Azure is agreed with the supervisor, and an update to the original documentation on that basis. This is the only open item. Confirm with Nayra before starting.

## 10. Testing and KPIs

These numbers come from the original documentation. They are targets we will measure.

| Part | Metric | Target | How we measure |
|---|---|---|---|
| Reminders | Reminder arrives within one minute of the scheduled time (app open) | 95% or more | 20 test reminders, comparing `due_at` to the time shown |
| Chatbot | Answers backed by a record with its source shown | 95% or more | The fixed question set |
| Chatbot | Fallback message when no record exists | 95% or more | Same set |
| Chatbot | Response time | 5 seconds or less | Timing during the same test |

**Chatbot question set** (one fixed file, `tests/chat_questions.json`, 30 questions):

- 15 questions whose answer exists, each with the expected record next to it.
- 10 questions whose answer does not exist (expected `no_info`).
- 5 medical advice questions (expected `refused`).

**Example unit test** (`tests/test_occurrences.py`):

```python
from datetime import date, time
from app.models import Event
from app.services.occurrences import occurs_on


def make_event(**kw):
    base = dict(is_active=True, start_date=date(2026, 12, 1), time_of_day=time(20, 0),
                recurrence="none", days_of_week=None, end_date=None)
    return Event(**{**base, **kw})


def test_one_time_event_only_on_its_day():
    e = make_event()
    assert occurs_on(e, date(2026, 12, 1))
    assert not occurs_on(e, date(2026, 12, 2))


def test_weekly_event_on_selected_days():
    e = make_event(recurrence="weekly", days_of_week="4")   # Friday
    assert occurs_on(e, date(2026, 12, 4))
    assert not occurs_on(e, date(2026, 12, 5))


def test_event_stops_after_end_date():
    e = make_event(recurrence="daily", end_date=date(2026, 12, 3))
    assert not occurs_on(e, date(2026, 12, 4))
```

Run `pytest` from the `backend` folder.

## 11. Plan and Checklist

**Phase 1: Foundation (together, 2 days)**

- [ ] `backend` folder in the repo with the structure above
- [ ] `models.py`, `database.py`, `config.py`, `main.py`
- [ ] The server runs and `/docs` opens for all three

**Phase 2: Each member on her part**

Member 1 (Calendar):
- [ ] `get_occurrences` with its tests (first 3 days)
- [ ] The seed script
- [ ] Events CRUD with input validation
- [ ] `/schedule/today` and `/schedule?date=`

Member 2 (Reminders):
- [ ] VAPID keys and `/push/vapid-public-key`
- [ ] `/push/subscribe` and `/reminders/test`
- [ ] A test push arriving on a real phone
- [ ] The scheduler connected to `get_occurrences` and `reminder_log`
- [ ] `/reminders/active`

Member 3 (Chatbot):
- [ ] Groq account and key, and a prompt test with a hand-written context
- [ ] Facts CRUD
- [ ] `retrieval.py` connected to the database
- [ ] `/chat` with source validation and the three statuses
- [ ] The 30-question file

**Phase 3: Integration**

- [ ] The full flow: the caregiver adds a reminder, it shows in the patient's schedule, it arrives on time, and the chatbot answers about it
- [ ] Integration with the frontend
- [ ] Share our `familiar_people` shape with the face recognition team

**Phase 4: Testing and delivery**

- [ ] Measure the KPIs and record the results
- [ ] Document the limitations (push with the app closed, iPhone)
- [ ] Run the full demo from one laptop (Member 2's) and one phone through the tunnel
- [ ] If time is left after testing, Member 1 builds a simple login

## 12. Common Problems

| Problem | Likely cause | Fix |
|---|---|---|
| A reminder is sent twice | The server runs with more than one worker | Use a single worker. The unique constraint in `reminder_log` also protects against it |
| A reminder arrives at the wrong time | The machine's time zone is not Cairo | Set the machine to Cairo time |
| Push does not reach the phone | The page is not HTTPS, notifications are not allowed, or battery saver is on | Use an HTTPS tunnel and check permissions |
| Push does not work on iPhone | The web app is not on the home screen | Add it first, then open it from the icon |
| Error after editing `models.py` | The old database still exists | Delete `rekindle.db` and run the seed |
| The chatbot answers from general knowledge | The prompt is not strict enough | `temperature = 0` and validate `source_ids` in code |
| The model returns text that is not JSON | Some models add text around the JSON | The code returns `no_info` if parsing fails. Try another model if it repeats |
| HTTP 429 from Groq | Rate limit exceeded | Change `LLM_MODEL` to `openai/gpt-oss-20b` |
| The frontend cannot reach the API | CORS or a wrong address | CORS is open. Use the laptop's IP with `uvicorn --host 0.0.0.0` |
| Git conflict | Two people edited a shared file | Shared files are edited by agreement, in a separate commit |

## 13. Final Integration (December 7, 2026)

Calendar, reminders and chatbot are merged and run together. The code in `backend/` is the
reference now; where it differs from the snippets above, the code is right:

| Topic | In the code |
|---|---|
| `main.py` | The plain imports from section 3. The early test pages were replaced by the web app |
| `POST /chat` response | `status`, `answer`, `sources` as `[{type, id, label}]` (section 8), plus `source_ids` (`["event:12"]`) for convenience. `type` is `event`, `fact`, `person` or `patient` |
| Adding a reminder from the chat | `POST /chat` can answer with `status: "proposal"` and a `proposed_event` object (same shape as the `POST /events` body). The chatbot saves nothing: the frontend shows `answer` with a confirm button, and on confirm sends `proposed_event` unchanged to `POST /events`. `status: "clarify"` means the name or time was missing or unclear (or an edit/delete was asked, which the chat does not do); show `answer` and let the caregiver retype |
| Chat fixed messages | Arabic or English, chosen by the language of the question |
| Chat context | Event details appear once; schedule lines are `2026-12-08 Tue 20:00 -> event:3` to stay inside Groq's tokens-per-minute limit |
| Chat errors | 503 when `LLM_API_KEY` is empty, 429 on the LLM rate limit, 502 on other LLM errors |
| `GET /reminders/active` | A list (empty when nothing is due), each item with `expires_at` |
| Failed pushes | Retried until the 5 minute grace window ends |
| Time | `app/clock.py` gives Cairo time (`TIMEZONE` in `.env`), so the machine's own time zone no longer matters. Needs the `tzdata` package on Windows (in `requirements.txt`) |
| Sign-in | `POST /auth/login` returns a token. With `AUTH_REQUIRED=true` the caregiver endpoints (`/events`, `/facts`, `/chat`, `GET /schedule?date=`) need `Authorization: Bearer <token>`; the patient view (`/schedule/today`, `/reminders/active`, `/push/...`) never does. Off by default |
| CORS | `CORS_ORIGINS` in `.env` (`*` by default) |
| Backup LLM | `LLM_BACKUP_MODEL` (and optionally `LLM_BACKUP_BASE_URL`, `LLM_BACKUP_API_KEY`): used automatically when the main model is rate limited or down |
| Own data | `python -m scripts.seed --file seed_data.json` (see `CALENDAR.md`) |

Details per part: `CALENDAR.md`, `REMINDERS.md`. Tests: `pytest` from `backend`.
**Turning sign-in on:** in `.env` set `AUTH_REQUIRED=true`, a long random `AUTH_SECRET` and a
`CAREGIVER_PASSWORD`, run the seed again (it stores only the password hash), restart the server.
In `/docs` use the "Authorize" button with the `access_token` from `POST /auth/login`.

**Chatbot KPI result (December 7, 2026, Groq `openai/gpt-oss-120b`, built-in patient):** 30/30 correct,
typical reply 0.8 s, slowest 1.5 s, none over the 5 second target (with `LLM_REASONING_EFFORT=low`).

Example of a proposal:

```json
{
  "status": "proposal",
  "answer": "اقتراح تذكير جديد (دواء): «دواء السكر»، مرة واحدة يوم الإثنين 2026-12-07، الساعة 22:00. النص الذي سيظهر للمريض: «وقت دواء السكر». لم يُحفظ بعد؛ يُرجى التأكيد لإضافته.",
  "source_ids": [],
  "sources": [],
  "proposed_event": {
    "type": "medication", "title": "دواء السكر", "message": "وقت دواء السكر",
    "start_date": "2026-12-07", "time_of_day": "22:00:00",
    "recurrence": "none", "days_of_week": null, "end_date": null
  }
}
```

**Future work:** alert the caregiver when the patient reports a symptom. It needs a patient input
channel (the voice assistant planned in the project documentation), which this phase does not have.

Live chatbot KPI run (needs `LLM_API_KEY`): set `RUN_LIVE_LLM_TESTS=1` and run
`pytest -s tests/test_chatbot.py -k live`.

---

The code snippets in sections 3 to 8 are the original plan; see section 13. When you run it for the first time, check for errors and send them back if you get stuck.

## 14. The Whole System from One Server (December 9, 2026)

The backend now also serves the face recognition web app, so one address runs everything.
Full steps and what to try: **`RUN_ALL.md`** in the project root.

| Address | For | What it is |
|---|---|---|
| `/caregiver` | caregiver | The dashboard: add people, make an enrollment link, see who has recorded their face |
| `/face/enroll.html?t=…` | a relative | The link the caregiver sends: records the face on the relative's own phone |
| `/face/` | patient | Recognition on the device; downloads the registered people by itself |

New endpoints: `/people` (caregiver) and `/face-api/...` (guarded by the link's token and by the
device key). New tables: `face_profiles`, `enroll_invites` (created on start-up; no migration needed).

## 15. Facts on the Patient's Screen (December 10, 2026)

Approved facts used to reach only the chatbot, which only the caregiver talks to. A fact now has a switch, `show_to_patient`, off by default. The caregiver turns it on for facts that are kind to read and written to the patient ("Your daughter Mona lives in Alexandria"), and leaves it off for medical or sensitive ones (an allergy, a diagnosis).

| Endpoint | Who | What |
| --- | --- | --- |
| `POST /facts`, `PUT /facts/{id}` | caregiver | accept `show_to_patient` (left out of a `PUT`: unchanged) |
| `GET /remember` | patient view, open | id and text of active facts with the switch on |

The patient screen shows these one at a time in a "remember" card and moves to the next every 20 seconds. The chatbot still reads every active fact. An older database gets the new column at server start.

## 16. The Web App on the Same Server (December 10, 2026)

The React web app now lives in `frontend/`. After `npm run build` the server serves
`frontend/dist` itself: `/` and `/patient` are the patient's screen, `/caregiver` the
dashboard, `/login` the sign-in page. The older page of links moved to `/team`.

`/patient` is both a page and an API path. A browser opening the page asks for HTML and gets
the app; the app's own request asks for JSON and gets the API. `FRONTEND_DIR` in `.env` points
the server at another build folder. How to run: `RUN_ALL.md`.

## 17. Words Written for the Patient (December 10, 2026)

Two things the caregiver now writes to the patient, in the second person:

- **A fact's wording for the patient** (`patient_text`). The caregiver's own text stays as it
  is for the chatbot. Switching a fact to "shown to the patient" opens a review window;
  `POST /facts/rephrase` asks the LLM for a suggestion and saves nothing, and the caregiver
  edits and approves it. `GET /remember` returns this wording.
- **A line per person** (`patient_line`, `PUT /people/{id}/line`), for example "بنتك، ساكنة في
  الإسكندرية". It travels with the face profiles (`GET /face-api/profiles`, field `line`), so
  the patient's device shows it under the name the moment it recognises the person, without
  any new request. The same lines take turns in the "remember" card.
