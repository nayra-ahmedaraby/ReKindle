"""Reminders part (Member 2): push subscriptions, the scheduler job, /reminders endpoints."""
import json
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

import pytest
from pywebpush import WebPushException

from app.config import settings
from app.models import Event, PushSubscription, ReminderLog
from app.routers import reminders as reminders_router
from app.services import push_sender
from app.services.scheduler import GRACE, occurrences_in_window, send_due_reminders

SUB = {"endpoint": "https://push.example.com/abc", "keys": {"p256dh": "p256dh-key", "auth": "auth-key"}}
NOW = datetime(2026, 12, 7, 20, 0, 10)      # a Monday, 10 seconds after a 20:00 reminder


@pytest.fixture
def vapid(monkeypatch):
    monkeypatch.setattr(settings, "VAPID_PUBLIC_KEY", "public-key")
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "private_key.pem")
    monkeypatch.setattr(settings, "VAPID_SUBJECT", "mailto:team@example.com")


@pytest.fixture
def sent_pushes(monkeypatch, vapid):
    """Replace pywebpush.webpush with a recorder; every push "succeeds"."""
    calls: list[dict] = []
    monkeypatch.setattr(push_sender, "webpush", lambda **kw: calls.append(kw))
    return calls


def add_event(db, **kw) -> Event:
    base = dict(patient_id=settings.PATIENT_ID, type="medication", title="Pressure med",
                message="Time for the pressure med", start_date=date(2026, 12, 1),
                time_of_day=time(20, 0), recurrence="daily")
    event = Event(**{**base, **kw})
    db.add(event)
    db.commit()
    return event


def add_subscription(db, endpoint=SUB["endpoint"]) -> PushSubscription:
    sub = PushSubscription(patient_id=settings.PATIENT_ID, endpoint=endpoint, p256dh="p", auth="a")
    db.add(sub)
    db.commit()
    return sub


def freeze_router_clock(monkeypatch, now: datetime):
    monkeypatch.setattr(reminders_router.clock, "now", lambda: now)


# ---------- /push ----------


def test_vapid_public_key(client, vapid):
    assert client.get("/push/vapid-public-key").json() == {"public_key": "public-key"}


def test_vapid_public_key_missing_returns_503(client, monkeypatch):
    monkeypatch.setattr(settings, "VAPID_PUBLIC_KEY", "")
    assert client.get("/push/vapid-public-key").status_code == 503


def test_subscribe_saves_the_browser_subscription(client, session_factory):
    r = client.post("/push/subscribe", json=SUB)
    assert r.status_code == 201
    assert r.json()["endpoint"] == SUB["endpoint"]
    with session_factory() as db:
        row = db.query(PushSubscription).one()
        assert (row.patient_id, row.p256dh, row.auth) == (settings.PATIENT_ID, "p256dh-key", "auth-key")


def test_subscribing_twice_keeps_one_row_and_refreshes_keys(client, session_factory):
    client.post("/push/subscribe", json=SUB)
    again = {**SUB, "keys": {"p256dh": "new-p256dh", "auth": "new-auth"}}
    assert client.post("/push/subscribe", json=again).status_code == 201
    with session_factory() as db:
        row = db.query(PushSubscription).one()
        assert (row.p256dh, row.auth) == ("new-p256dh", "new-auth")


def test_subscribe_accepts_extra_browser_fields(client):
    # subscription.toJSON() also contains expirationTime
    assert client.post("/push/subscribe", json={**SUB, "expirationTime": None}).status_code == 201


@pytest.mark.parametrize("payload", [
    {},
    {"endpoint": "https://push.example.com/abc"},
    {"endpoint": "not-a-url", "keys": SUB["keys"]},
    {"endpoint": SUB["endpoint"], "keys": {"p256dh": "", "auth": "a"}},
    {"endpoint": SUB["endpoint"], "keys": {"p256dh": "p"}},
])
def test_subscribe_validation(client, payload):
    assert client.post("/push/subscribe", json=payload).status_code == 422


def test_unsubscribe_removes_it_and_is_safe_to_repeat(client, session_factory):
    client.post("/push/subscribe", json=SUB)
    for _ in range(2):
        r = client.request("DELETE", "/push/subscribe", json={"endpoint": SUB["endpoint"]})
        assert r.status_code == 204
    with session_factory() as db:
        assert db.query(PushSubscription).count() == 0


# ---------- push_sender ----------


def test_push_payload_and_vapid_arguments(db, sent_pushes):
    add_subscription(db)
    occ = {"event_id": 3, "type": "medication", "title": "دواء الضغط", "message": "وقت دواء الضغط",
           "due_at": datetime(2026, 12, 7, 20, 0)}

    assert push_sender.send_push_to_patient(db, settings.PATIENT_ID, occ) is True

    call = sent_pushes[0]
    assert call["subscription_info"] == {"endpoint": SUB["endpoint"], "keys": {"p256dh": "p", "auth": "a"}}
    assert call["vapid_private_key"] == "private_key.pem"
    assert call["vapid_claims"] == {"sub": "mailto:team@example.com"}
    assert call["ttl"] == settings.REMINDER_DISPLAY_MINUTES * 60
    assert json.loads(call["data"]) == {
        "title": "دواء الضغط", "body": "وقت دواء الضغط", "event_id": 3,
        "type": "medication", "due_at": "2026-12-07T20:00:00",
    }


def test_push_goes_to_every_subscription(db, sent_pushes):
    add_subscription(db, "https://push.example.com/phone")
    add_subscription(db, "https://push.example.com/laptop")
    occ = {"event_id": 1, "title": "t", "message": "m"}
    assert push_sender.send_push_to_patient(db, settings.PATIENT_ID, occ) is True
    assert len(sent_pushes) == 2


def test_push_without_subscriptions_returns_false(db, sent_pushes):
    assert push_sender.send_push_to_patient(db, settings.PATIENT_ID, {"event_id": 1, "title": "t", "message": "m"}) is False
    assert sent_pushes == []


def test_push_without_vapid_settings_returns_false_and_sends_nothing(db, monkeypatch):
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "")
    calls = []
    monkeypatch.setattr(push_sender, "webpush", lambda **kw: calls.append(kw))
    add_subscription(db)
    assert push_sender.send_push_to_patient(db, settings.PATIENT_ID, {"event_id": 1, "title": "t", "message": "m"}) is False
    assert calls == []


@pytest.mark.parametrize("status_code, kept", [(404, 0), (410, 0), (500, 1)])
def test_expired_subscription_is_deleted_other_errors_keep_it(db, monkeypatch, vapid, status_code, kept):
    add_subscription(db)

    def failing(**kw):
        raise WebPushException("push failed", response=SimpleNamespace(status_code=status_code))

    monkeypatch.setattr(push_sender, "webpush", failing)
    assert push_sender.send_push_to_patient(db, settings.PATIENT_ID, {"event_id": 1, "title": "t", "message": "m"}) is False
    assert db.query(PushSubscription).count() == kept


def test_one_broken_subscription_does_not_block_the_others(db, monkeypatch, vapid):
    add_subscription(db, "https://push.example.com/broken")
    add_subscription(db, "https://push.example.com/good")
    delivered = []

    def flaky(**kw):
        if kw["subscription_info"]["endpoint"].endswith("broken"):
            raise ConnectionError("network down")
        delivered.append(kw)

    monkeypatch.setattr(push_sender, "webpush", flaky)
    assert push_sender.send_push_to_patient(db, settings.PATIENT_ID, {"event_id": 1, "title": "t", "message": "m"}) is True
    assert len(delivered) == 1
    assert db.query(PushSubscription).count() == 2


# ---------- the scheduler job ----------


def test_due_reminder_is_pushed_and_logged_once(db, session_factory, sent_pushes):
    event = add_event(db)
    add_subscription(db)

    assert send_due_reminders(now=NOW, session_factory=session_factory) == 1
    assert send_due_reminders(now=NOW + timedelta(seconds=30), session_factory=session_factory) == 0

    assert len(sent_pushes) == 1
    log = db.query(ReminderLog).one()
    assert (log.event_id, log.due_at, log.status, log.sent_at) == (event.id, datetime(2026, 12, 7, 20, 0), "sent", NOW)


@pytest.mark.parametrize("now, expected", [
    (datetime(2026, 12, 7, 19, 59, 59), 0),     # not due yet
    (datetime(2026, 12, 7, 20, 0, 0), 1),       # exactly on time
    (datetime(2026, 12, 7, 20, 4, 59), 1),      # server was down, still inside the grace window
    (datetime(2026, 12, 7, 20, 5, 0), 0),       # too late: a stale reminder is not sent
])
def test_grace_window(db, session_factory, sent_pushes, now, expected):
    add_event(db)
    add_subscription(db)
    assert send_due_reminders(now=now, session_factory=session_factory) == expected
    assert len(sent_pushes) == expected


def test_failed_push_is_logged_then_retried_until_it_works(db, session_factory, sent_pushes):
    add_event(db)

    # No browser subscribed yet -> failed
    assert send_due_reminders(now=NOW, session_factory=session_factory) == 0
    assert db.query(ReminderLog).one().status == "failed"

    # The patient view subscribes a minute later, still inside the grace window
    add_subscription(db)
    later = NOW + timedelta(minutes=1)
    assert send_due_reminders(now=later, session_factory=session_factory) == 1
    db.expire_all()
    log = db.query(ReminderLog).one()               # still one row for this occurrence
    assert (log.status, log.sent_at) == ("sent", later)


def test_only_due_events_are_sent(db, session_factory, sent_pushes):
    add_subscription(db)
    add_event(db, title="due now")
    add_event(db, title="later today", time_of_day=time(22, 0))
    add_event(db, title="deleted", is_active=False)
    add_event(db, title="not on Monday", recurrence="weekly", days_of_week="4")
    add_event(db, title="ended", end_date=date(2026, 12, 6))

    assert send_due_reminders(now=NOW, session_factory=session_factory) == 1
    assert json.loads(sent_pushes[0]["data"])["title"] == "due now"


def test_two_events_at_the_same_time_are_both_sent(db, session_factory, sent_pushes):
    add_subscription(db)
    add_event(db, title="first")
    add_event(db, title="second")
    assert send_due_reminders(now=NOW, session_factory=session_factory) == 2
    assert db.query(ReminderLog).count() == 2


def test_reminder_just_before_midnight_is_still_sent_after_midnight(db, session_factory, sent_pushes):
    add_subscription(db)
    add_event(db, time_of_day=time(23, 58))
    now = datetime(2026, 12, 8, 0, 1)
    assert send_due_reminders(now=now, session_factory=session_factory) == 1
    assert db.query(ReminderLog).one().due_at == datetime(2026, 12, 7, 23, 58)


def test_daily_event_is_sent_again_the_next_day(db, session_factory, sent_pushes):
    add_subscription(db)
    add_event(db)
    assert send_due_reminders(now=NOW, session_factory=session_factory) == 1
    assert send_due_reminders(now=NOW + timedelta(days=1), session_factory=session_factory) == 1
    assert db.query(ReminderLog).count() == 2


def test_job_survives_an_error_and_returns_zero(session_factory, monkeypatch):
    from app.services import scheduler as scheduler_module

    def boom(*args, **kwargs):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(scheduler_module, "occurrences_in_window", boom)
    assert send_due_reminders(now=NOW, session_factory=session_factory) == 0


def test_occurrences_in_window_is_sorted_and_half_open(db):
    add_event(db, title="b", time_of_day=time(20, 0))
    add_event(db, title="a", time_of_day=time(19, 57))
    add_event(db, title="old", time_of_day=time(19, 55))     # 19:55 + 5 min == 20:00 -> already over
    items = occurrences_in_window(db, settings.PATIENT_ID, datetime(2026, 12, 7, 20, 0), GRACE)
    assert [i["title"] for i in items] == ["a", "b"]


# ---------- /reminders ----------


def test_active_reminder_appears_then_clears_on_its_own(client, db, monkeypatch):
    event = add_event(db)

    freeze_router_clock(monkeypatch, datetime(2026, 12, 7, 19, 59, 59))
    assert client.get("/reminders/active").json() == []

    freeze_router_clock(monkeypatch, datetime(2026, 12, 7, 20, 2))
    assert client.get("/reminders/active").json() == [{
        "event_id": event.id, "type": "medication", "title": "Pressure med",
        "message": "Time for the pressure med",
        "due_at": "2026-12-07T20:00:00", "expires_at": "2026-12-07T20:05:00",
    }]

    freeze_router_clock(monkeypatch, datetime(2026, 12, 7, 20, 5))
    assert client.get("/reminders/active").json() == []


def test_active_reminder_works_with_no_push_setup_at_all(client, db, monkeypatch):
    """The fallback plan: no VAPID keys, no subscription, the reminder still shows."""
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "")
    add_event(db)
    freeze_router_clock(monkeypatch, NOW)
    assert len(client.get("/reminders/active").json()) == 1


def test_active_reminder_follows_the_display_setting(client, db, monkeypatch):
    monkeypatch.setattr(settings, "REMINDER_DISPLAY_MINUTES", 2)
    add_event(db)
    freeze_router_clock(monkeypatch, datetime(2026, 12, 7, 20, 3))
    assert client.get("/reminders/active").json() == []


def test_deleted_event_stops_being_active(client, db, monkeypatch):
    event = add_event(db)
    freeze_router_clock(monkeypatch, NOW)
    assert client.delete(f"/events/{event.id}").status_code == 204
    assert client.get("/reminders/active").json() == []


def test_test_push_endpoint(client, db, sent_pushes):
    assert client.post("/reminders/test").json() == {"sent": False, "subscriptions": 0, "problem": "no_subscription"}
    add_subscription(db)
    assert client.post("/reminders/test").json() == {"sent": True, "subscriptions": 1, "problem": None}
    assert json.loads(sent_pushes[0]["data"])["title"] == "Rekindle"
    assert db.query(ReminderLog).count() == 0        # a test push is not a reminder


def test_test_push_without_vapid_returns_503(client, monkeypatch):
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "")
    assert client.post("/reminders/test").status_code == 503


# ---------- the full flow ----------


def test_caregiver_adds_event_then_schedule_reminder_and_chat_context_all_see_it(
    client, db, session_factory, sent_pushes, monkeypatch
):
    from app.services.retrieval import retrieve_context

    created = client.post("/events", json={
        "type": "medication", "title": "دواء الضغط", "message": "وقت دواء الضغط",
        "start_date": "2026-12-07", "time_of_day": "20:00", "recurrence": "daily",
    }).json()
    client.post("/push/subscribe", json=SUB)

    # 1. the patient's schedule
    day = client.get("/schedule", params={"date": "2026-12-07"}).json()
    assert [o["event_id"] for o in day] == [created["id"]]

    # 2. the push at the scheduled time
    assert send_due_reminders(now=NOW, session_factory=session_factory) == 1
    assert json.loads(sent_pushes[0]["data"])["event_id"] == created["id"]

    # 3. the full-screen reminder
    freeze_router_clock(monkeypatch, NOW)
    assert client.get("/reminders/active").json()[0]["message"] == "وقت دواء الضغط"

    # 4. the chatbot's records
    ctx = retrieve_context(db, settings.PATIENT_ID, today=date(2026, 12, 7))
    assert f"event:{created['id']}" in ctx["by_id"]
    assert f"2026-12-07 Mon 20:00 -> event:{created['id']}" in ctx["context_text"]
