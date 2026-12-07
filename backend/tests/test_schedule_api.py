from app import clock
from datetime import date, timedelta

TODAY = clock.today()


def event(**changes):
    base = {
        "type": "medication",
        "title": "Medication",
        "message": "Time for your medication",
        "start_date": TODAY.isoformat(),
        "time_of_day": "20:00",
        "recurrence": "daily",
    }
    return {**base, **changes}


def test_today_is_empty_without_events(client):
    r = client.get("/schedule/today")
    assert r.status_code == 200
    assert r.json() == []


def test_today_is_sorted_by_time(client):
    client.post("/events", json=event(title="Evening", time_of_day="20:00"))
    client.post("/events", json=event(title="Morning", time_of_day="08:00"))
    client.post("/events", json=event(title="Noon", time_of_day="12:00", recurrence="none"))

    items = client.get("/schedule/today").json()

    assert [i["title"] for i in items] == ["Morning", "Noon", "Evening"]
    assert items[0]["due_at"] == f"{TODAY.isoformat()}T08:00:00"
    assert set(items[0]) == {"event_id", "type", "title", "message", "due_at"}


def test_today_hides_events_that_start_later(client):
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    client.post("/events", json=event(title="Tomorrow", start_date=tomorrow, recurrence="none"))
    assert client.get("/schedule/today").json() == []


def test_schedule_for_a_given_day(client):
    in_3_days = TODAY + timedelta(days=3)
    client.post("/events", json=event(title="Daily"))
    client.post("/events", json=event(title="Appointment", type="appointment",
                                      start_date=in_3_days.isoformat(), recurrence="none",
                                      time_of_day="11:00"))

    r = client.get("/schedule", params={"date": in_3_days.isoformat()})

    assert r.status_code == 200
    assert [i["title"] for i in r.json()] == ["Appointment", "Daily"]


def test_schedule_weekly_event_only_on_its_weekday(client):
    # find the next Friday (weekday 4), starting from today
    friday = TODAY + timedelta(days=(4 - TODAY.weekday()) % 7)
    client.post("/events", json=event(title="Visit", recurrence="weekly", days_of_week="4",
                                      start_date=TODAY.isoformat()))

    on_friday = client.get("/schedule", params={"date": friday.isoformat()}).json()
    day_after = client.get("/schedule", params={"date": (friday + timedelta(days=1)).isoformat()}).json()

    assert [i["title"] for i in on_friday] == ["Visit"]
    assert day_after == []


def test_schedule_requires_a_valid_date(client):
    assert client.get("/schedule").status_code == 422
    assert client.get("/schedule", params={"date": "tomorrow"}).status_code == 422


def test_deleted_events_disappear_from_the_schedule(client):
    event_id = client.post("/events", json=event()).json()["id"]
    assert len(client.get("/schedule/today").json()) == 1

    client.delete(f"/events/{event_id}")

    assert client.get("/schedule/today").json() == []
