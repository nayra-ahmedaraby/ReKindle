import pytest

# The example body from the team README
VALID = {
    "type": "medication",
    "title": "Blood pressure medication",
    "message": "Time for your blood pressure medication",
    "start_date": "2026-12-02",
    "time_of_day": "20:00",
    "recurrence": "daily",
    "days_of_week": None,
    "end_date": None,
}


def body(**changes):
    return {**VALID, **changes}


# ---------- POST /events ----------

def test_create_event(client):
    r = client.post("/events", json=VALID)
    assert r.status_code == 201
    data = r.json()
    assert data["id"] == 1
    assert data["patient_id"] == 1
    assert data["title"] == "Blood pressure medication"
    assert data["time_of_day"] == "20:00:00"
    assert data["recurrence"] == "daily"
    assert data["is_active"] is True


def test_create_event_trims_whitespace_and_drops_seconds(client):
    r = client.post("/events", json=body(title="  Walk  ", time_of_day="09:30:45"))
    assert r.status_code == 201
    assert r.json()["title"] == "Walk"
    assert r.json()["time_of_day"] == "09:30:00"


def test_weekly_days_are_normalized(client):
    r = client.post("/events", json=body(recurrence="weekly", days_of_week="4, 0,0"))
    assert r.status_code == 201
    assert r.json()["days_of_week"] == "0,4"


def test_days_of_week_is_cleared_for_non_weekly_events(client):
    r = client.post("/events", json=body(recurrence="daily", days_of_week="1,2"))
    assert r.status_code == 201
    assert r.json()["days_of_week"] is None


@pytest.mark.parametrize(
    "changes",
    [
        {"type": "party"},                                          # unknown type
        {"recurrence": "monthly"},                                  # unknown recurrence
        {"recurrence": "weekly", "days_of_week": None},             # weekly needs days
        {"recurrence": "weekly", "days_of_week": ""},
        {"recurrence": "weekly", "days_of_week": "7"},              # out of range
        {"recurrence": "weekly", "days_of_week": "-1"},
        {"recurrence": "weekly", "days_of_week": "mon,tue"},        # not numbers
        {"end_date": "2026-12-01"},                                 # before start_date
        {"title": ""},
        {"title": "   "},
        {"message": ""},
        {"title": "x" * 101},
        {"message": "x" * 201},
        {"start_date": "not-a-date"},
        {"time_of_day": "25:00"},
        {"time_of_day": "20:00+02:00"},                             # time zones are not allowed
    ],
)
def test_validation_errors(client, changes):
    assert client.post("/events", json=body(**changes)).status_code == 422


def test_end_date_equal_to_start_date_is_allowed(client):
    assert client.post("/events", json=body(end_date="2026-12-02")).status_code == 201


def test_missing_required_fields(client):
    assert client.post("/events", json={"title": "Only a title"}).status_code == 422


# ---------- GET /events ----------

def test_list_events_empty(client):
    assert client.get("/events").json() == []


def test_list_events_ordered_by_start_date_then_time(client):
    client.post("/events", json=body(title="Late", start_date="2026-12-03", time_of_day="09:00"))
    client.post("/events", json=body(title="Evening", start_date="2026-12-02", time_of_day="20:00"))
    client.post("/events", json=body(title="Morning", start_date="2026-12-02", time_of_day="08:00"))

    titles = [e["title"] for e in client.get("/events").json()]
    assert titles == ["Morning", "Evening", "Late"]


# ---------- PUT /events/{id} ----------

def test_update_event(client):
    event_id = client.post("/events", json=VALID).json()["id"]

    r = client.put(f"/events/{event_id}", json=body(title="New title", time_of_day="21:15"))

    assert r.status_code == 200
    assert r.json()["title"] == "New title"
    assert r.json()["time_of_day"] == "21:15:00"
    assert client.get("/events").json()[0]["title"] == "New title"


def test_update_validates_like_create(client):
    event_id = client.post("/events", json=VALID).json()["id"]
    r = client.put(f"/events/{event_id}", json=body(recurrence="weekly", days_of_week=None))
    assert r.status_code == 422


def test_update_missing_event_is_404(client):
    assert client.put("/events/999", json=VALID).status_code == 404


# ---------- DELETE /events/{id} ----------

def test_delete_is_a_soft_delete(client, session_factory):
    from app.models import Event

    event_id = client.post("/events", json=VALID).json()["id"]

    assert client.delete(f"/events/{event_id}").status_code == 204
    assert client.get("/events").json() == []

    # the row is still in the database, just inactive
    with session_factory() as db:
        assert db.get(Event, event_id).is_active is False


def test_delete_twice_or_missing_is_404(client):
    event_id = client.post("/events", json=VALID).json()["id"]
    client.delete(f"/events/{event_id}")
    assert client.delete(f"/events/{event_id}").status_code == 404
    assert client.delete("/events/999").status_code == 404


def test_deleted_event_cannot_be_updated(client):
    event_id = client.post("/events", json=VALID).json()["id"]
    client.delete(f"/events/{event_id}")
    assert client.put(f"/events/{event_id}", json=VALID).status_code == 404
