"""Context retrieval for the caregiver chatbot (owner: Member 3).

Collects the patient's latest active records (patient profile, approved facts,
familiar people, today's and upcoming schedule occurrences, and active event
rules). Uses Member 1's get_occurrences() whenever available, and falls back
safely to computing occurrences directly from Event if not.

All dates and times use Cairo local time without timezone conversions.
"""
from datetime import date, datetime, timedelta
from importlib import import_module

from sqlalchemy.orm import Session

from app import clock
from app.models import ApprovedFact, Event, FamiliarPerson, Patient, ReminderAck

WEEKDAY_NAMES = {
    0: "Monday (الإثنين)",
    1: "Tuesday (الثلاثاء)",
    2: "Wednesday (الأربعاء)",
    3: "Thursday (الخميس)",
    4: "Friday (الجمعة)",
    5: "Saturday (السبت)",
    6: "Sunday (الأحد)",
}


def _load_get_occurrences():
    """Return Member 1's get_occurrences() if available, otherwise None."""
    try:
        module = import_module("app.services.occurrences")
    except ModuleNotFoundError as ex:
        if ex.name == "app.services.occurrences":
            return None
        raise
    return getattr(module, "get_occurrences", None)


def _fallback_occurs_on(event: Event, day: date) -> bool:
    """Safe fallback schedule matcher using Event directly."""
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
        return day.weekday() in days
    return False


def _fallback_get_occurrences(db: Session, patient_id: int, day: date) -> list[dict]:
    """Compute a day's occurrences from active Event rows when get_occurrences is absent."""
    events = (
        db.query(Event)
        .filter(Event.patient_id == patient_id, Event.is_active.is_(True))
        .all()
    )
    items = [
        {
            "event_id": e.id,
            "type": e.type,
            "title": e.title,
            "message": e.message,
            "due_at": datetime.combine(day, e.time_of_day),
        }
        for e in events
        if _fallback_occurs_on(e, day)
    ]
    return sorted(items, key=lambda x: (x["due_at"], x["event_id"]))


def _format_days_of_week(days_of_week: str | None) -> str:
    if not days_of_week:
        return ""
    names = []
    for part in days_of_week.split(","):
        part = part.strip()
        if part.isdigit() and int(part) in WEEKDAY_NAMES:
            names.append(WEEKDAY_NAMES[int(part)])
    return ", ".join(names)


def _format_event_text(event: Event) -> str:
    time_str = event.time_of_day.strftime("%H:%M")
    parts = [
        f"{event.title} ({event.type}) at {time_str} Cairo time",
        f"message: {event.message}",
        f"recurrence: {event.recurrence}",
        f"start_date: {event.start_date.isoformat()}",
    ]
    if event.recurrence == "weekly" and event.days_of_week:
        parts.append(f"days: {_format_days_of_week(event.days_of_week)}")
    if event.end_date:
        parts.append(f"end_date: {event.end_date.isoformat()}")
    return " | ".join(parts)


RECURRENCE_LABELS = {"none": "once", "daily": "daily", "weekly": "weekly"}


def _format_event_label(event: Event) -> str:
    """Short human label shown to the caregiver as the source of an answer."""
    time_str = event.time_of_day.strftime("%H:%M")
    if event.recurrence == "none":
        when = f"{event.start_date.isoformat()} {time_str}"
    elif event.recurrence == "weekly":
        when = f"weekly ({_format_days_of_week(event.days_of_week)}) {time_str}"
    else:
        when = f"{RECURRENCE_LABELS.get(event.recurrence, event.recurrence)} {time_str}"
    return f"{event.title} - {when}"


def _format_occurrence_line(occ: dict) -> str:
    """One compact line per occurrence: the details live once, in the rules section.

    Repeating the title and message on every line made the prompt about three
    times larger than needed (Groq allows only 8,000 tokens per minute).
    """
    due_at: datetime = occ["due_at"]
    return f"{due_at.strftime('%Y-%m-%d %a %H:%M')} -> event:{occ['event_id']}"


def retrieve_context(
    db: Session,
    patient_id: int,
    question: str = "",
    today: date | None = None,
    lookahead_days: int = 7,
    now: datetime | None = None,
) -> dict:
    """Retrieve all active grounded records for the patient in Cairo time."""
    now = now or clock.now()
    current_day = today or now.date()

    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    facts = (
        db.query(ApprovedFact)
        .filter(ApprovedFact.patient_id == patient_id, ApprovedFact.is_active.is_(True))
        .order_by(ApprovedFact.id)
        .all()
    )
    people = (
        db.query(FamiliarPerson)
        .filter(FamiliarPerson.patient_id == patient_id)
        .order_by(FamiliarPerson.id)
        .all()
    )
    events = (
        db.query(Event)
        .filter(Event.patient_id == patient_id, Event.is_active.is_(True))
        .order_by(Event.start_date, Event.time_of_day, Event.id)
        .all()
    )

    occurrences_fn = _load_get_occurrences()
    used_occurrences_service = occurrences_fn is not None
    resolve_occurrences = occurrences_fn or _fallback_get_occurrences

    today_occurrences = resolve_occurrences(db, patient_id, current_day)
    upcoming_occurrences: list[dict] = []
    for offset in range(1, lookahead_days + 1):
        future_day = current_day + timedelta(days=offset)
        for occ in resolve_occurrences(db, patient_id, future_day):
            upcoming_occurrences.append({"date": future_day, **occ})

    # What was already due yesterday and today, and whether the patient pressed "Done"
    confirmations: list[dict] = []
    for day in (current_day - timedelta(days=1), current_day):
        for occ in resolve_occurrences(db, patient_id, day):
            due_at = clock.normalize(occ["due_at"])
            if clock.to_instant(occ["due_at"]) <= clock.to_instant(now):
                confirmations.append({"event_id": occ["event_id"], "type": occ["type"], "title": occ["title"],
                                      "due_at": due_at, "done_at": None})
    if confirmations:
        acks = {
            (a.event_id, a.due_at): a.done_at
            for a in db.query(ReminderAck).filter(ReminderAck.due_at.in_([c["due_at"] for c in confirmations]))
        }
        for c in confirmations:
            c["done_at"] = acks.get((c["event_id"], c["due_at"]))

    items: list[dict] = []
    if patient is not None:
        items.append(
            {
                "source_id": f"patient:{patient.id}",
                "type": "patient",
                "id": patient.id,
                "label": patient.name,
                "text": f"Patient name: {patient.name}",
            }
        )

    for fact in facts:
        items.append(
            {
                "source_id": f"fact:{fact.id}",
                "type": "fact",
                "id": fact.id,
                "label": fact.text,
                "text": fact.text,
            }
        )

    for person in people:
        note_part = f" — {person.note}" if person.note else ""
        items.append(
            {
                "source_id": f"person:{person.id}",
                "type": "person",
                "id": person.id,
                "label": f"{person.name} ({person.relation})",
                "text": f"{person.name} ({person.relation}){note_part}",
            }
        )

    for event in events:
        items.append(
            {
                "source_id": f"event:{event.id}",
                "type": "event",
                "id": event.id,
                "label": _format_event_label(event),
                "text": _format_event_text(event),
            }
        )

    by_id = {item["source_id"]: item for item in items}

    lines = [
        f"Current Cairo date: {current_day.isoformat()} ({WEEKDAY_NAMES[current_day.weekday()]})",
        f"Current Cairo time: {now.strftime('%H:%M')}",
        "",
    ]

    if patient is not None:
        lines.append("=== PATIENT PROFILE ===")
        lines.append(f"[patient:{patient.id}] Name: {patient.name}")
        lines.append("")

    lines.append("=== APPROVED FACTS ===")
    if facts:
        for fact in facts:
            lines.append(f"[fact:{fact.id}] {fact.text}")
    else:
        lines.append("(none)")
    lines.append("")

    lines.append("=== FAMILIAR PEOPLE ===")
    if people:
        for person in people:
            lines.append(f"[person:{person.id}] {by_id[f'person:{person.id}']['text']}")
    else:
        lines.append("(none)")
    lines.append("")

    lines.append("=== ACTIVE EVENTS (details of every event id used in the schedules below) ===")
    if events:
        for event in events:
            lines.append(f"[event:{event.id}] {by_id[f'event:{event.id}']['text']}")
    else:
        lines.append("(none)")
    lines.append("")

    lines.append("=== TODAY'S SCHEDULE (CAIRO TIME) ===")
    if today_occurrences:
        for occ in today_occurrences:
            lines.append(_format_occurrence_line(occ))
    else:
        lines.append("(none)")
    lines.append("")

    lines.append('=== REMINDER CONFIRMATIONS (patient pressed "Done"; any other due reminder of yesterday/today has none) ===')
    pressed = [c for c in confirmations if c["done_at"]]
    for c in pressed:
        lines.append(f"event:{c['event_id']} due {c['due_at'].strftime('%Y-%m-%d %H:%M')} | Done pressed {c['done_at'].strftime('%H:%M')}")
    if not pressed:
        lines.append("(none)")
    lines.append("")

    lines.append(f"=== UPCOMING SCHEDULE (NEXT {lookahead_days} DAYS, CAIRO TIME) ===")
    if upcoming_occurrences:
        for occ in upcoming_occurrences:
            lines.append(_format_occurrence_line(occ))
    else:
        lines.append("(none)")

    return {
        "question": question,
        "today": current_day,
        "now": now,
        "used_occurrences_service": used_occurrences_service,
        "items": items,
        "by_id": by_id,
        "patient_name": patient.name if patient is not None else None,
        "confirmations": confirmations,
        "today_occurrences": today_occurrences,
        "upcoming_occurrences": upcoming_occurrences,
        "context_text": "\n".join(lines),
    }
