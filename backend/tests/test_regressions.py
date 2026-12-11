"""Regression tests: one test per bug found in the code review of December 8, 2026."""
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

import httpx
import pytest
from openai import BadRequestError

from app import clock
from app.config import settings
from app.models import Caregiver, Event, Patient, PushSubscription, ReminderLog
from app.routers import events as events_router
from app.services import auth as auth_service
from app.services import llm as llm_service
from app.services import push_sender
from app.services.scheduler import GRACE, occurrences_in_window, send_due_reminders

NOW = datetime(2026, 12, 7, 20, 0, 10)
EVENT = {"type": "medication", "title": "Med", "message": "Med time",
         "start_date": "2026-12-07", "time_of_day": "20:00", "recurrence": "daily"}


@pytest.fixture
def vapid(monkeypatch):
    monkeypatch.setattr(settings, "VAPID_PRIVATE_KEY", "private_key.pem")
    monkeypatch.setattr(settings, "VAPID_SUBJECT", "mailto:team@example.com")


def add_event(db, **kw) -> Event:
    base = dict(patient_id=settings.PATIENT_ID, type="medication", title="Med", message="Med time",
                start_date=date(2026, 12, 1), time_of_day=time(20, 0), recurrence="daily")
    event = Event(**{**base, **kw})
    db.add(event)
    db.commit()
    return event


def add_subscription(db, name: str) -> PushSubscription:
    sub = PushSubscription(patient_id=settings.PATIENT_ID, endpoint=f"https://push.example.com/{name}",
                           p256dh="p", auth="a")
    db.add(sub)
    db.commit()
    return sub


# ---------- 1. reminders without a seeded patient row ----------


def test_reminders_are_pushed_even_when_the_patient_row_is_missing(db, session_factory, monkeypatch, vapid):
    db.query(Patient).delete()
    db.commit()
    add_event(db)
    add_subscription(db, "phone")
    calls = []
    monkeypatch.setattr(push_sender, "webpush", lambda **kw: calls.append(kw))
    assert send_due_reminders(now=NOW, session_factory=session_factory) == 1
    assert len(calls) == 1


# ---------- 2 and 3. who may subscribe, and to which address ----------


@pytest.mark.parametrize("endpoint", [
    "http://push.example.com/abc",                      # not https
    "http://localhost:6379/x",
    "https://localhost/x",
    "https://169.254.169.254/latest/meta-data",
    "https://10.0.0.5/push",
    "https://evil.example.org/push.example.com",
    "https://push.example.com.evil.org/abc",
    "https://user:pass@push.example.com/abc",
])
def test_subscribe_refuses_addresses_that_are_not_a_push_service(client, endpoint):
    body = {"endpoint": endpoint, "keys": {"p256dh": "p", "auth": "a"}}
    assert client.post("/push/subscribe", json=body).status_code == 422


@pytest.mark.parametrize("endpoint", [
    "https://fcm.googleapis.com/fcm/send/abc",
    "https://updates.push.services.mozilla.com/wpush/v2/abc",
    "https://wns2-par02p.notify.windows.com/w/?token=abc",
    "https://web.push.apple.com/abc",
])
def test_subscribe_accepts_the_real_browser_push_services(client, endpoint):
    body = {"endpoint": endpoint, "keys": {"p256dh": "p", "auth": "a"}}
    assert client.post("/push/subscribe", json=body).status_code == 201


def test_old_subscription_to_an_unknown_address_is_removed_not_called(db, monkeypatch, vapid):
    db.add(PushSubscription(patient_id=settings.PATIENT_ID, endpoint="http://localhost:6379/x", p256dh="p", auth="a"))
    db.commit()
    calls = []
    monkeypatch.setattr(push_sender, "webpush", lambda **kw: calls.append(kw))
    assert push_sender.send_push_to_patient(db, settings.PATIENT_ID, {"event_id": 1, "title": "t", "message": "m"}) is False
    assert calls == [] and db.query(PushSubscription).count() == 0


# ---------- 4. a device that failed is tried again ----------


def test_device_that_failed_is_retried_and_the_other_is_not_pushed_twice(db, session_factory, monkeypatch, vapid):
    add_event(db)
    add_subscription(db, "phone")
    add_subscription(db, "tablet")
    state = {"tablet_works": False}
    calls = []

    def webpush(**kw):
        name = kw["subscription_info"]["endpoint"].rsplit("/", 1)[1]
        if name == "tablet" and not state["tablet_works"]:
            raise ConnectionError("network down")
        calls.append(name)

    monkeypatch.setattr(push_sender, "webpush", webpush)

    assert send_due_reminders(now=NOW, session_factory=session_factory) == 1
    assert db.query(ReminderLog).one().status == "partial"

    state["tablet_works"] = True
    assert send_due_reminders(now=NOW + timedelta(seconds=30), session_factory=session_factory) == 0
    db.expire_all()
    assert db.query(ReminderLog).one().status == "sent"
    assert calls == ["phone", "tablet"]                 # the phone got it once

    assert send_due_reminders(now=NOW + timedelta(seconds=60), session_factory=session_factory) == 0
    assert calls == ["phone", "tablet"]


# ---------- 5. the nights the Cairo clock changes ----------


def test_reminder_in_the_skipped_hour_comes_one_hour_later(db):
    """30 April 2027: 00:00 jumps to 01:00, so 00:30 never shows on the clock."""
    add_event(db, time_of_day=time(0, 30))
    assert occurrences_in_window(db, settings.PATIENT_ID, datetime(2027, 4, 30, 1, 10), GRACE) == []
    items = occurrences_in_window(db, settings.PATIENT_ID, datetime(2027, 4, 30, 1, 31), GRACE)
    assert [i["due_at"] for i in items] == [datetime(2027, 4, 30, 1, 30)]


def test_reminder_in_the_repeated_hour_shows_only_the_first_time(db):
    """28 October 2027: 23:00 to 23:59 happens twice."""
    add_event(db, time_of_day=time(23, 30))
    first = datetime(2027, 10, 28, 23, 31)
    second = datetime(2027, 10, 28, 23, 31, fold=1)
    assert len(occurrences_in_window(db, settings.PATIENT_ID, first, GRACE)) == 1
    assert occurrences_in_window(db, settings.PATIENT_ID, second, GRACE) == []


def test_ordinary_days_are_unchanged(db):
    add_event(db)
    items = occurrences_in_window(db, settings.PATIENT_ID, NOW, GRACE)
    assert [i["due_at"] for i in items] == [datetime(2026, 12, 7, 20, 0)]


def test_token_lifetime_is_not_shifted_by_the_clock_change(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_SECRET", "test-secret")
    monkeypatch.setattr(settings, "AUTH_TOKEN_HOURS", 12)
    monkeypatch.setattr(clock, "now", lambda: datetime(2027, 4, 29, 20, 0))
    token, _ = auth_service.create_token(1)
    # 12 real hours later the clock shows 09:00, not 08:00
    monkeypatch.setattr(clock, "now", lambda: datetime(2027, 4, 30, 8, 30))
    assert auth_service.read_token(token) == 1
    monkeypatch.setattr(clock, "now", lambda: datetime(2027, 4, 30, 9, 0))
    assert auth_service.read_token(token) is None


# ---------- 6. unusual LLM replies ----------


def context(db):
    from app.services.retrieval import retrieve_context
    return retrieve_context(db, settings.PATIENT_ID)


def fake_client(create):
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


@pytest.mark.parametrize("completion", [
    SimpleNamespace(choices=[]),
    SimpleNamespace(choices=None),
    SimpleNamespace(choices=[SimpleNamespace(message=None)]),
    SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None))]),
])
def test_empty_llm_reply_becomes_no_info(db, completion):
    result = llm_service.answer_question("What is his name?", context(db), client=fake_client(lambda **kw: completion))
    assert result["status"] == "no_info"


def bad_request(message: str) -> BadRequestError:
    response = httpx.Response(400, request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"))
    return BadRequestError(message, response=response, body=None)


def test_groq_invalid_json_error_becomes_no_info(db):
    def create(**kw):
        raise bad_request("Failed to generate JSON (code: json_validate_failed)")

    result = llm_service.answer_question("What is his name?", context(db), client=fake_client(create))
    assert result["status"] == "no_info"


def test_other_rejected_requests_are_still_errors(db):
    def create(**kw):
        raise bad_request("content filter")

    with pytest.raises(BadRequestError):
        llm_service.answer_question("What is his name?", context(db), client=fake_client(create))


# ---------- 7. events that can never happen ----------


def test_weekly_event_with_no_matching_day_before_its_end_is_refused(client):
    # 8 to 10 December 2026 is Tuesday to Thursday: no Monday in it
    body = {**EVENT, "recurrence": "weekly", "days_of_week": "0", "start_date": "2026-12-08", "end_date": "2026-12-10"}
    assert client.post("/events", json=body).status_code == 422
    assert client.post("/events", json={**body, "days_of_week": "0,3"}).status_code == 201
    assert client.post("/events", json={**body, "end_date": "2026-12-14"}).status_code == 201


@pytest.mark.parametrize("changes, expected", [
    ({"recurrence": "none", "start_date": "2026-12-07", "time_of_day": "19:59"}, 422),    # one minute ago
    ({"recurrence": "none", "start_date": "2026-12-07", "time_of_day": "20:01"}, 201),
    ({"recurrence": "daily", "start_date": "2026-12-01", "end_date": "2026-12-06"}, 422),  # ended yesterday
    ({"recurrence": "daily", "start_date": "2026-12-01"}, 201),                            # still running
])
def test_new_event_that_is_already_over_is_refused(client, monkeypatch, changes, expected):
    monkeypatch.setattr(events_router, "_now", lambda: datetime(2026, 12, 7, 20, 0))
    assert client.post("/events", json={**EVENT, **changes}).status_code == expected


def test_an_old_event_can_still_be_edited(client, monkeypatch):
    created = client.post("/events", json={**EVENT, "recurrence": "none"}).json()
    monkeypatch.setattr(events_router, "_now", lambda: datetime(2026, 12, 20, 0, 0))
    r = client.put(f"/events/{created['id']}", json={**EVENT, "recurrence": "none", "title": "Renamed"})
    assert r.status_code == 200


# ---------- 8. facts stay small ----------


def test_fact_length_and_count_are_limited(client, monkeypatch):
    assert client.post("/facts", json={"text": "x" * settings.FACT_MAX_CHARS}).status_code == 201
    assert client.post("/facts", json={"text": "x" * (settings.FACT_MAX_CHARS + 1)}).status_code == 422
    assert client.put("/facts/1", json={"text": "x" * (settings.FACT_MAX_CHARS + 1)}).status_code == 422

    monkeypatch.setattr(settings, "MAX_ACTIVE_FACTS", 2)
    assert client.post("/facts", json={"text": "second"}).status_code == 201
    assert client.post("/facts", json={"text": "third"}).status_code == 409
    client.patch("/facts/1/deactivate")
    assert client.post("/facts", json={"text": "third"}).status_code == 201


# ---------- sign-in ----------


@pytest.fixture
def caregiver(db, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(settings, "AUTH_SECRET", "test-secret")
    row = Caregiver(id=1, patient_id=settings.PATIENT_ID, username="caregiver",
                    password_hash=auth_service.hash_password("right password"))
    db.add(row)
    db.commit()
    return row


def login(client, password):
    return client.post("/auth/login", json={"username": "caregiver", "password": password})


def test_sign_in_is_paused_after_too_many_wrong_passwords(client, caregiver, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILURES", 3)
    for _ in range(3):
        assert login(client, "wrong").status_code == 401
    assert login(client, "wrong").status_code == 429
    assert login(client, "right password").status_code == 429     # paused for this address


def test_a_correct_sign_in_clears_the_count(client, caregiver, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILURES", 3)
    for _ in range(2):
        login(client, "wrong")
    assert login(client, "right password").status_code == 200
    for _ in range(2):
        assert login(client, "wrong").status_code == 401
    assert login(client, "right password").status_code == 200


def test_changing_the_password_ends_old_tokens(client, caregiver, db):
    headers = {"Authorization": f"Bearer {login(client, 'right password').json()['access_token']}"}
    assert client.get("/events", headers=headers).status_code == 200
    caregiver.password_hash = auth_service.hash_password("new password")
    db.commit()
    assert client.get("/events", headers=headers).status_code == 401


# ---------- the chatbot never says a medication was taken ----------


@pytest.mark.parametrize("question", [
    "Did he take his morning medication today?",
    "Has the blood pressure pill been taken?",
    "Was his medication skipped yesterday?",
    "هل المريض أخذ دواء الضغط النهارده؟",
    "خد دوا الصبح؟",
    "هو نسي الدواء امبارح؟",
])
def test_intake_question_is_never_answered_in_the_models_words(db, question):
    """Before any medication was due there is nothing to report; later the code writes the answer."""
    from app.services.retrieval import retrieve_context

    db.add(Event(patient_id=settings.PATIENT_ID, type="medication", title="دواء الضغط", message="m",
                 start_date=date(2026, 12, 7), time_of_day=time(20, 0), recurrence="daily"))
    db.commit()
    reply = '{"status": "answered", "answer": "Yes, he took it.", "source_ids": ["event:1"]}'
    completion = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))])

    early = retrieve_context(db, settings.PATIENT_ID, now=datetime(2026, 12, 7, 9, 0))
    result = llm_service.answer_question(question, early, client=fake_client(lambda **kw: completion))
    assert result["status"] == "no_info" and result["sources"] == []

    late = retrieve_context(db, settings.PATIENT_ID, now=datetime(2026, 12, 8, 21, 0))
    result = llm_service.answer_question(question, late, client=fake_client(lambda **kw: completion))
    assert result["status"] == "answered" and result["source_ids"] == ["event:1"]
    assert "Yes, he took it" not in result["answer"]
    assert "has not pressed" in result["answer"] or "لم يضغط" in result["answer"]


def test_intake_check_leaves_schedule_questions_alone():
    import json
    from pathlib import Path

    questions = json.loads((Path(__file__).parent / "chat_questions.json").read_text(encoding="utf-8"))
    flagged = [q["question"] for q in questions if llm_service.asks_about_intake(q["question"])]
    assert flagged == ["هل المريض أخذ دواء الضغط النهارده؟", "Did he take his morning medication today?"]
    for question in ["امتى ياخد دواء الضغط؟", "What medications does he take today?",
                     "When should he take the morning medication?", "دواء الصبح الساعة كام؟"]:
        assert not llm_service.asks_about_intake(question), question


# ---------- settings ----------


def test_database_and_key_paths_do_not_depend_on_the_start_folder():
    from app import config

    assert not settings.DATABASE_URL.startswith("sqlite:///./")
    assert config._key_path("missing_key.pem") == "missing_key.pem"
    assert config._key_path("-----BEGIN PRIVATE KEY-----") == "-----BEGIN PRIVATE KEY-----"


# ---------- completing a reminder request after "clarify" ----------


def reply(payload: str):
    completion = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=payload))])
    seen = {}

    def create(**kw):
        seen["user"] = kw["messages"][1]["content"]
        return completion

    return fake_client(create), seen


@pytest.mark.parametrize("message", [
    "دواء السكر اليوم الساعه 10",
    "دواء السكر اليوم الساعة 10 مساءً",
    "diabetes medication today at 10 pm",
    "Dentist tomorrow 16:30",
])
def test_name_and_time_alone_is_never_answered_with_no_info(db, message):
    client, _ = reply('{"status": "no_info", "answer": "", "source_ids": []}')
    assert llm_service.answer_question(message, context(db), client=client)["status"] == "clarify"


def test_details_check_leaves_real_questions_alone():
    import json
    from pathlib import Path

    questions = json.loads((Path(__file__).parent / "chat_questions.json").read_text(encoding="utf-8"))
    assert [q["question"] for q in questions if llm_service.looks_like_reminder_details(q["question"])] == []
    for question in ["دواء الصبح الساعة كام؟", "What is due at 10 pm?", "فصيلة دم المريض إيه"]:
        assert not llm_service.looks_like_reminder_details(question), question


def test_follow_up_is_read_together_with_the_request_it_completes(client, monkeypatch):
    proposal = ('{"status": "proposal", "answer": "", "source_ids": [], "event": {"type": "medication", '
                '"title": "دواء السكر", "message": "وقت دواء السكر", "start_date": "2099-01-01", '
                '"time_of_day": "22:00", "recurrence": "none", "days_of_week": null, "end_date": null}}')
    fake, seen = reply(proposal)
    monkeypatch.setattr(llm_service, "get_llm_client", lambda: fake)
    r = client.post("/chat", json={"question": "الساعة 10 مساءً",
                                   "previous_question": "فكر المريض بدوا السكر النهاردة"})
    assert r.json()["status"] == "proposal"
    assert "Question: فكر المريض بدوا السكر النهاردة الساعة 10 مساءً" in seen["user"]


def test_follow_up_that_is_still_unclear_asks_again_instead_of_no_info(client, monkeypatch):
    fake, _ = reply('{"status": "no_info", "answer": "", "source_ids": []}')
    monkeypatch.setattr(llm_service, "get_llm_client", lambda: fake)
    r = client.post("/chat", json={"question": "بعد الغدا", "previous_question": "فكر المريض بدوا السكر"})
    assert r.json()["status"] == "clarify"


def test_clarify_example_is_a_complete_request():
    for lang in ("ar", "en"):
        example = llm_service.CLARIFY_MESSAGES[lang].split(":")[-1].strip(" ).")
        assert llm_service.looks_like_add_request(example), example
