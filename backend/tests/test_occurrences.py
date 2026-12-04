from datetime import date, time

from app.config import settings
from app.models import Event
from app.services.occurrences import get_occurrences, occurs_on

# 2026-12-02 is a Wednesday, so the days below are easy to follow:
WED = date(2026, 12, 2)
THU = date(2026, 12, 3)
FRI = date(2026, 12, 4)   # weekday() == 4
SAT = date(2026, 12, 5)
MON = date(2026, 12, 7)   # weekday() == 0


def make_event(**kw) -> Event:
    defaults = dict(
        patient_id=settings.PATIENT_ID,
        type="medication",
        title="Medication",
        message="Time for your medication",
        start_date=WED,
        time_of_day=time(20, 0),
        recurrence="none",
        days_of_week=None,
        end_date=None,
        is_active=True,
    )
    defaults.update(kw)
    return Event(**defaults)


# ---------- occurs_on ----------

def test_one_time_event_only_on_its_day():
    e = make_event(recurrence="none")
    assert occurs_on(e, WED) is True
    assert occurs_on(e, THU) is False


def test_nothing_happens_before_start_date():
    for recurrence, days in [("none", None), ("daily", None), ("weekly", "0,1,2,3,4,5,6")]:
        e = make_event(recurrence=recurrence, days_of_week=days)
        assert occurs_on(e, date(2026, 12, 1)) is False


def test_daily_event_every_day():
    e = make_event(recurrence="daily")
    assert all(occurs_on(e, d) for d in (WED, THU, FRI, SAT, MON, date(2027, 6, 1)))


def test_daily_event_stops_after_end_date_but_includes_it():
    e = make_event(recurrence="daily", end_date=FRI)
    assert occurs_on(e, FRI) is True        # the end date itself still counts
    assert occurs_on(e, SAT) is False


def test_weekly_event_on_selected_days_only():
    e = make_event(recurrence="weekly", days_of_week="4")   # Friday
    assert occurs_on(e, FRI) is True
    assert occurs_on(e, SAT) is False
    assert occurs_on(e, date(2026, 12, 11)) is True         # the next Friday


def test_weekly_event_with_several_days():
    e = make_event(start_date=date(2026, 11, 30), recurrence="weekly", days_of_week="0,2,4")  # Mon, Wed, Fri
    assert occurs_on(e, MON) is True
    assert occurs_on(e, WED) is True
    assert occurs_on(e, FRI) is True
    assert occurs_on(e, THU) is False
    assert occurs_on(e, SAT) is False


def test_weekly_event_respects_end_date():
    e = make_event(recurrence="weekly", days_of_week="4", end_date=date(2026, 12, 10))
    assert occurs_on(e, FRI) is True
    assert occurs_on(e, date(2026, 12, 11)) is False        # Friday, but after end_date


def test_weekly_event_without_days_never_happens():
    assert occurs_on(make_event(recurrence="weekly", days_of_week=None), FRI) is False
    assert occurs_on(make_event(recurrence="weekly", days_of_week=""), FRI) is False


def test_inactive_event_never_happens():
    e = make_event(recurrence="daily", is_active=False)
    assert occurs_on(e, WED) is False


def test_unknown_recurrence_never_happens():
    assert occurs_on(make_event(recurrence="monthly"), WED) is False


# ---------- get_occurrences ----------

def test_get_occurrences_sorted_by_time_with_full_datetime(db):
    db.add_all([
        make_event(title="Evening", time_of_day=time(20, 0), recurrence="daily"),
        make_event(title="Morning", time_of_day=time(8, 0), recurrence="daily"),
        make_event(title="Noon", time_of_day=time(12, 30), recurrence="none"),
    ])
    db.commit()

    items = get_occurrences(db, settings.PATIENT_ID, WED)

    assert [i["title"] for i in items] == ["Morning", "Noon", "Evening"]
    assert items[0]["due_at"].isoformat() == "2026-12-02T08:00:00"
    assert set(items[0]) == {"event_id", "type", "title", "message", "due_at"}


def test_get_occurrences_skips_other_days_and_inactive_events(db):
    db.add_all([
        make_event(title="Today only", recurrence="none"),
        make_event(title="Deleted", recurrence="daily", is_active=False),
        make_event(title="Friday only", recurrence="weekly", days_of_week="4"),
    ])
    db.commit()

    assert [i["title"] for i in get_occurrences(db, settings.PATIENT_ID, WED)] == ["Today only"]
    assert [i["title"] for i in get_occurrences(db, settings.PATIENT_ID, FRI)] == ["Friday only"]


def test_get_occurrences_only_for_the_given_patient(db):
    from app.models import Patient

    db.add(Patient(id=2, name="Other Patient"))
    db.add_all([
        make_event(title="Mine", recurrence="daily"),
        make_event(title="Theirs", recurrence="daily", patient_id=2),
    ])
    db.commit()

    assert [i["title"] for i in get_occurrences(db, settings.PATIENT_ID, WED)] == ["Mine"]


def test_get_occurrences_same_time_has_stable_order(db):
    db.add_all([
        make_event(title="First", time_of_day=time(9, 0), recurrence="daily"),
        make_event(title="Second", time_of_day=time(9, 0), recurrence="daily"),
    ])
    db.commit()

    assert [i["title"] for i in get_occurrences(db, settings.PATIENT_ID, WED)] == ["First", "Second"]
