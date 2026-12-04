# Calendar part (Member 1)

Files I own:

| File | What it does |
|---|---|
| `app/services/occurrences.py` | `occurs_on()` and `get_occurrences()`: the schedule logic everyone else uses |
| `app/routers/events.py` | Event CRUD (add, list, edit, soft delete) with validation |
| `app/routers/schedule.py` | `GET /schedule/today` and `GET /schedule?date=YYYY-MM-DD` |
| `scripts/seed.py` | Fills the database with the fake patient |
| `tests/` | 55 tests (occurrences, events API, schedule API, seed) |

## Run it (from the `backend` folder)

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                  # Windows: copy .env.example .env
python -m scripts.seed                                # fake data (clears everything first)
uvicorn app.main:app --reload                         # then open http://localhost:8000/docs
pytest                                                # run the tests
```

## The contract for Members 2 and 3

```python
from datetime import date
from app.services.occurrences import get_occurrences

get_occurrences(db, patient_id, date.today())
# -> [{"event_id": 1, "type": "medication", "title": "...", "message": "...",
#      "due_at": datetime(2026, 12, 4, 20, 0)}, ...]   sorted by due_at
```

## Event fields

- `type`: `appointment` | `medication` | `activity`
- `recurrence`: `none` | `daily` | `weekly`
- `days_of_week`: only for `weekly`, a string like `"0,2,4"` (Monday = 0 ... Sunday = 6)
- `end_date`: optional, the last day the event can happen (inclusive)
- `time_of_day`: `"HH:MM"` in Cairo time (seconds are dropped, time zones are rejected)
- `DELETE` is a soft delete (`is_active = false`); a deleted event answers 404 afterwards

## Notes

- `app/main.py` skips routers/services that do not exist yet (push, reminders, facts, chat, scheduler),
  so the calendar runs alone. After all three parts are merged, the plain imports from the README can replace it.
- The seed's patient-facing texts and approved facts are in Arabic on purpose (the chatbot answers in the
  language of the question). English translations are in the comments of `scripts/seed.py`.
