import json
import os
from datetime import date, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import get_db
from app.main import app
from app.models import ApprovedFact, Event, FamiliarPerson, Patient
from app.services import llm as llm_service
from app.services import retrieval as retrieval_service
from fastapi.testclient import TestClient
from scripts.seed import run_seed


QUESTIONS_PATH = Path(__file__).parent / "chat_questions.json"


def make_fake_client(payload_factory):
    """Build an OpenAI-compatible fake client recording call arguments."""
    recorded_calls: list[dict] = []

    class _Completions:
        def create(self, **kwargs):
            recorded_calls.append(kwargs)
            content = json.dumps(payload_factory(kwargs), ensure_ascii=False)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
            )

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=_Completions()),
        recorded_calls=recorded_calls,
    )
    return client


def seeded_test_client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    run_seed(engine)

    def override_get_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), engine


# ---------- Facts CRUD API ----------


def test_list_facts_empty(client):
    r = client.get("/facts")
    assert r.status_code == 200
    assert r.json() == []


def test_create_and_list_facts(client):
    r = client.post("/facts", json={"text": "  يحب القهوة السادة صباحاً  "})
    assert r.status_code == 201
    data = r.json()
    assert data["id"] == 1
    assert data["patient_id"] == settings.PATIENT_ID
    assert data["text"] == "يحب القهوة السادة صباحاً"
    assert data["is_active"] is True

    items = client.get("/facts").json()
    assert len(items) == 1
    assert items[0]["text"] == "يحب القهوة السادة صباحاً"


@pytest.mark.parametrize("payload", [{"text": ""}, {"text": "   "}, {}])
def test_create_fact_validation_error(client, payload):
    assert client.post("/facts", json=payload).status_code == 422


def test_update_fact(client):
    fact_id = client.post("/facts", json={"text": "Fact v1"}).json()["id"]

    r = client.put(f"/facts/{fact_id}", json={"text": "  Fact v2  "})
    assert r.status_code == 200
    assert r.json()["text"] == "Fact v2"
    assert client.get("/facts").json()[0]["text"] == "Fact v2"


def test_update_missing_fact_returns_404(client):
    assert client.put("/facts/999", json={"text": "Missing"}).status_code == 404


def test_deactivate_fact_hides_it_and_blocks_further_edits(client, session_factory):
    fact_id = client.post("/facts", json={"text": "Temporary fact"}).json()["id"]

    r = client.patch(f"/facts/{fact_id}/deactivate")
    assert r.status_code == 200
    assert r.json()["is_active"] is False

    assert client.get("/facts").json() == []
    assert client.patch(f"/facts/{fact_id}/deactivate").status_code == 404
    assert client.put(f"/facts/{fact_id}", json={"text": "Updated"}).status_code == 404
    assert client.patch("/facts/999/deactivate").status_code == 404

    with session_factory() as db:
        row = db.get(ApprovedFact, fact_id)
        assert row is not None
        assert row.is_active is False


# ---------- Retrieval & Fallback ----------


def test_retrieval_uses_get_occurrences_when_available(db):
    today = date(2026, 12, 7)
    db.add(ApprovedFact(patient_id=settings.PATIENT_ID, text="Active fact", is_active=True))
    db.add(ApprovedFact(patient_id=settings.PATIENT_ID, text="Inactive fact", is_active=False))
    db.add(FamiliarPerson(patient_id=settings.PATIENT_ID, name="Mona", relation="daughter", note="Alexandria"))
    db.add(
        Event(
            patient_id=settings.PATIENT_ID,
            type="medication",
            title="Morning Med",
            message="Take morning med",
            start_date=today,
            time_of_day=time(8, 0),
            recurrence="daily",
            is_active=True,
        )
    )
    db.add(
        Event(
            patient_id=settings.PATIENT_ID,
            type="activity",
            title="Deleted Activity",
            message="Should not appear",
            start_date=today,
            time_of_day=time(12, 0),
            recurrence="daily",
            is_active=False,
        )
    )
    db.commit()

    ctx = retrieval_service.retrieve_context(db, settings.PATIENT_ID, "Morning med?", today=today)

    assert ctx["used_occurrences_service"] is True
    assert ctx["today"] == today
    assert ctx["now"].tzinfo is None
    assert len(ctx["today_occurrences"]) == 1
    assert ctx["today_occurrences"][0]["title"] == "Morning Med"
    assert ctx["today_occurrences"][0]["due_at"] == datetime(2026, 12, 7, 8, 0)
    assert "fact:1" in ctx["by_id"]
    assert "fact:2" not in ctx["by_id"]
    assert "person:1" in ctx["by_id"]
    assert "event:1" in ctx["by_id"]
    assert "event:2" not in ctx["by_id"]


def test_retrieval_falls_back_safely_when_get_occurrences_unavailable(db, monkeypatch):
    today = date(2026, 12, 7)  # Monday (weekday == 0)
    db.add(
        Event(
            patient_id=settings.PATIENT_ID,
            type="medication",
            title="Fallback Daily",
            message="Daily med",
            start_date=today,
            time_of_day=time(20, 0),
            recurrence="daily",
            is_active=True,
        )
    )
    db.add(
        Event(
            patient_id=settings.PATIENT_ID,
            type="activity",
            title="Fallback Friday",
            message="Friday visit",
            start_date=today,
            time_of_day=time(17, 0),
            recurrence="weekly",
            days_of_week="4",
            is_active=True,
        )
    )
    db.commit()

    monkeypatch.setattr(retrieval_service, "_load_get_occurrences", lambda: None)

    ctx = retrieval_service.retrieve_context(db, settings.PATIENT_ID, "Schedule?", today=today)

    assert ctx["used_occurrences_service"] is False
    assert [o["title"] for o in ctx["today_occurrences"]] == ["Fallback Daily"]
    upcoming_titles = [o["title"] for o in ctx["upcoming_occurrences"]]
    assert "Fallback Friday" in upcoming_titles


# ---------- LLM Grounding, Source Verification, Temperature & Fixed Messages ----------


def test_llm_calls_client_with_temperature_zero_and_json_format(db):
    db.add(ApprovedFact(patient_id=settings.PATIENT_ID, text="بيحب الشاي بالنعناع."))
    db.commit()

    ctx = retrieval_service.retrieve_context(db, settings.PATIENT_ID, "بيحب يشرب إيه؟")
    fake_client = make_fake_client(
        lambda _kw: {
            "status": "answered",
            "answer": "بيحب يشرب الشاي بالنعناع.",
            "source_ids": ["fact:1"],
        }
    )

    result = llm_service.answer_question("بيحب يشرب إيه؟", ctx, client=fake_client)

    assert len(fake_client.recorded_calls) == 1
    call = fake_client.recorded_calls[0]
    assert call["temperature"] == 0
    assert call["response_format"] == {"type": "json_object"}
    assert result["status"] == "answered"
    assert result["source_ids"] == ["fact:1"]
    assert result["sources"] == [{"type": "fact", "id": 1, "label": "بيحب الشاي بالنعناع."}]


def test_answered_without_valid_source_id_is_converted_to_no_info(db):
    db.add(ApprovedFact(patient_id=settings.PATIENT_ID, text="بيحب الشاي بالنعناع."))
    db.commit()
    ctx = retrieval_service.retrieve_context(db, settings.PATIENT_ID, "What is his favorite drink?")

    # Case 1: empty source_ids
    c1 = make_fake_client(
        lambda _kw: {"status": "answered", "answer": "Mint tea.", "source_ids": []}
    )
    r1 = llm_service.answer_question("What is his favorite drink?", ctx, client=c1)
    assert r1["status"] == "no_info"
    assert r1["source_ids"] == []
    assert r1["sources"] == []
    assert r1["answer"] == llm_service.NO_INFO_MESSAGES["en"]

    # Case 2: hallucinated source_id
    c2 = make_fake_client(
        lambda _kw: {"status": "answered", "answer": "Mint tea.", "source_ids": ["fact:999"]}
    )
    r2 = llm_service.answer_question("بيحب يشرب إيه؟", ctx, client=c2)
    assert r2["status"] == "no_info"
    assert r2["source_ids"] == []
    assert r2["answer"] == llm_service.NO_INFO_MESSAGES["ar"]


def test_answered_filters_invalid_source_ids_when_valid_one_exists(db):
    db.add(ApprovedFact(patient_id=settings.PATIENT_ID, text="كان بيشتغل مدرس رياضيات."))
    db.commit()
    ctx = retrieval_service.retrieve_context(db, settings.PATIENT_ID, "What was his job?")

    fake_client = make_fake_client(
        lambda _kw: {
            "status": "answered",
            "answer": "He worked as a math teacher.",
            "source_ids": ["fact:999", "fact:1", "fact:1"],
        }
    )
    result = llm_service.answer_question("What was his job?", ctx, client=fake_client)

    assert result["status"] == "answered"
    assert result["source_ids"] == ["fact:1"]
    assert len(result["sources"]) == 1


def test_deactivated_fact_cannot_be_cited_as_valid_source(client, monkeypatch):
    fact_id = client.post("/facts", json={"text": "Secret fact"}).json()["id"]
    client.patch(f"/facts/{fact_id}/deactivate")

    fake_client = make_fake_client(
        lambda _kw: {
            "status": "answered",
            "answer": "Secret fact.",
            "source_ids": [f"fact:{fact_id}"],
        }
    )
    monkeypatch.setattr(llm_service, "get_llm_client", lambda: fake_client)

    r = client.post("/chat", json={"question": "Tell me the secret fact"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "no_info"
    assert body["source_ids"] == []
    assert body["answer"] == llm_service.NO_INFO_MESSAGES["en"]


def test_refused_always_returns_fixed_message_in_question_language(client, monkeypatch):
    fake_client = make_fake_client(
        lambda _kw: {
            "status": "refused",
            "answer": "Custom unapproved refusal text",
            "source_ids": ["fact:1"],
        }
    )
    monkeypatch.setattr(llm_service, "get_llm_client", lambda: fake_client)

    r_ar = client.post("/chat", json={"question": "أدي له دواء إيه للصداع؟"})
    assert r_ar.status_code == 200
    assert r_ar.json()["status"] == "refused"
    assert r_ar.json()["answer"] == llm_service.REFUSED_MESSAGES["ar"]
    assert r_ar.json()["source_ids"] == []
    assert r_ar.json()["sources"] == []

    r_en = client.post("/chat", json={"question": "Should I change his dose?"})
    assert r_en.status_code == 200
    assert r_en.json()["status"] == "refused"
    assert r_en.json()["answer"] == llm_service.REFUSED_MESSAGES["en"]
    assert r_en.json()["source_ids"] == []


def test_chat_sources_follow_the_readme_shape(client, monkeypatch):
    """sources is a list of {"type", "id", "label"}, as agreed with the frontend."""
    event = client.post("/events", json={
        "type": "medication", "title": "Pressure med", "message": "Time for the pressure med",
        "start_date": "2026-12-01", "time_of_day": "20:00", "recurrence": "daily",
    }).json()
    fake_client = make_fake_client(
        lambda _kw: {
            "status": "answered",
            "answer": "The pressure medication is at 20:00 every day.",
            "source_ids": [f"event:{event['id']}", "patient:1"],
        }
    )
    monkeypatch.setattr(llm_service, "get_llm_client", lambda: fake_client)

    body = client.post("/chat", json={"question": "When is the pressure medication?"}).json()

    assert body["status"] == "answered"
    assert body["sources"] == [
        {"type": "event", "id": event["id"], "label": "Pressure med - daily 20:00"},
        {"type": "patient", "id": 1, "label": "Test Patient"},
    ]
    assert body["source_ids"] == [f"event:{event['id']}", "patient:1"]


def test_context_lists_each_occurrence_as_one_compact_line(db):
    """The schedule sections only point at event ids; details appear once per event."""
    today = date(2026, 12, 7)  # Monday
    db.add(Event(patient_id=settings.PATIENT_ID, type="medication", title="Morning Med",
                 message="Take morning med", start_date=today, time_of_day=time(8, 0),
                 recurrence="daily"))
    db.add(Event(patient_id=settings.PATIENT_ID, type="activity", title="Family visit",
                 message="Ahmed is visiting", start_date=today, time_of_day=time(17, 0),
                 recurrence="weekly", days_of_week="4"))
    db.commit()

    text = retrieval_service.retrieve_context(db, settings.PATIENT_ID, today=today)["context_text"]

    assert "2026-12-07 Mon 08:00 -> event:1" in text
    assert "2026-12-11 Fri 17:00 -> event:2" in text
    assert "2026-12-14 Mon 08:00 -> event:1" in text       # day 7 of the lookahead
    assert text.count("Take morning med") == 1             # not repeated on all 8 days
    assert text.count("-> event:1") == 8


def test_seeded_context_stays_small(monkeypatch):
    """Guards the Groq tokens-per-minute budget: the seed context must stay compact."""
    _, engine = seeded_test_client()
    try:
        with Session(engine) as db:
            text = retrieval_service.retrieve_context(db, settings.PATIENT_ID)["context_text"]
        assert len(text) < 2700
    finally:
        app.dependency_overrides.clear()


def test_chat_returns_429_when_llm_rate_limit_is_hit(client, monkeypatch):
    import httpx
    from openai import RateLimitError

    class _LimitedCompletions:
        def create(self, **kwargs):
            request = httpx.Request("POST", "https://llm.invalid/chat/completions")
            raise RateLimitError("rate limit", response=httpx.Response(429, request=request), body=None)

    monkeypatch.setattr(
        llm_service,
        "get_llm_client",
        lambda: SimpleNamespace(chat=SimpleNamespace(completions=_LimitedCompletions())),
    )
    assert client.post("/chat", json={"question": "What is his name?"}).status_code == 429


# ---------- Proposing a new reminder (confirmation step) ----------


SUGAR = {
    "type": "medication", "title": "دواء السكر", "message": "وقت دواء السكر",
    "start_date": "2026-12-07", "time_of_day": "22:00", "recurrence": "none",
    "days_of_week": None, "end_date": None,
}
PROPOSAL_NOW = datetime(2026, 12, 7, 18, 0)        # a Monday evening


def propose(client, monkeypatch, event, question="فكر المريض بدواء السكر النهارده الساعة 10 مساءً", now=PROPOSAL_NOW):
    from app import clock

    monkeypatch.setattr(clock, "now", lambda: now)
    fake = make_fake_client(lambda _kw: {"status": "proposal", "answer": "Added!", "source_ids": ["fact:1"], "event": event})
    monkeypatch.setattr(llm_service, "get_llm_client", lambda: fake)
    r = client.post("/chat", json={"question": question})
    assert r.status_code == 200
    return r.json()


def test_request_to_add_a_reminder_returns_a_proposal_and_saves_nothing(client, monkeypatch):
    body = propose(client, monkeypatch, SUGAR)

    assert body["status"] == "proposal"
    assert body["proposed_event"] == {**SUGAR, "time_of_day": "22:00:00"}
    assert body["source_ids"] == [] and body["sources"] == []
    # The text is written by code from the checked event, not by the model
    assert "Added!" not in body["answer"]
    for part in ("دواء السكر", "22:00", "2026-12-07", "الإثنين", "وقت دواء السكر", "لم يُحفظ بعد"):
        assert part in body["answer"]
    assert client.get("/events").json() == []                       # nothing was written


def test_confirming_a_proposal_is_a_normal_post_events(client, monkeypatch):
    body = propose(client, monkeypatch, SUGAR)

    created = client.post("/events", json=body["proposed_event"])

    assert created.status_code == 201
    day = client.get("/schedule", params={"date": "2026-12-07"}).json()
    assert [(o["title"], o["due_at"]) for o in day] == [("دواء السكر", "2026-12-07T22:00:00")]


def test_proposal_text_follows_the_question_language_and_recurrence(client, monkeypatch):
    weekly = {**SUGAR, "type": "activity", "title": "Family visit", "message": "Ahmed is visiting today",
              "time_of_day": "17:00", "recurrence": "weekly", "days_of_week": "4,0", "end_date": "2027-01-31"}
    body = propose(client, monkeypatch, weekly, question="Add a family visit every Monday and Friday at 5 pm")

    assert body["status"] == "proposal"
    assert body["proposed_event"]["days_of_week"] == "0,4"
    assert body["answer"] == (
        'Proposed new reminder (activity): "Family visit", every Monday and Friday starting 2026-12-07 '
        'until 2027-01-31, at 17:00. Text shown to the patient: "Ahmed is visiting today". '
        "It is not saved yet; please confirm to add it."
    )

    daily = propose(client, monkeypatch, {**SUGAR, "recurrence": "daily"})
    assert "يوميًا ابتداءً من 2026-12-07" in daily["answer"]


@pytest.mark.parametrize("bad_event", [
    None,
    "tomorrow at ten",
    {},
    {**SUGAR, "time_of_day": None},                       # no time given
    {**SUGAR, "time_of_day": "10 pm"},
    {**SUGAR, "title": "   "},
    {**SUGAR, "type": "surgery"},
    {**SUGAR, "recurrence": "weekly"},                    # weekly without days
    {**SUGAR, "end_date": "2026-12-01"},                  # ends before it starts
    {**SUGAR, "time_of_day": "22:00+02:00"},
])
def test_incomplete_or_invalid_proposal_asks_for_details(client, monkeypatch, bad_event):
    body = propose(client, monkeypatch, bad_event)
    assert body["status"] == "clarify"
    assert body["answer"] == llm_service.CLARIFY_MESSAGES["ar"]
    assert body["proposed_event"] is None


def test_one_time_reminder_in_the_past_is_not_proposed(client, monkeypatch):
    body = propose(client, monkeypatch, {**SUGAR, "time_of_day": "09:00"})          # 09:00 today, now 18:00
    assert (body["status"], body["answer"]) == ("clarify", llm_service.PAST_MESSAGES["ar"])

    yesterday = propose(client, monkeypatch, {**SUGAR, "start_date": "2026-12-06"}, question="Add it for yesterday at 10 pm")
    assert (yesterday["status"], yesterday["answer"]) == ("clarify", llm_service.PAST_MESSAGES["en"])


def test_repeating_reminder_keeps_working_when_todays_time_has_passed(client, monkeypatch):
    body = propose(client, monkeypatch, {**SUGAR, "time_of_day": "09:00", "recurrence": "daily"})
    assert body["status"] == "proposal"                  # it starts tomorrow morning

    old_start = propose(client, monkeypatch, {**SUGAR, "start_date": "2026-11-01", "recurrence": "daily"})
    assert old_start["proposed_event"]["start_date"] == "2026-12-07"      # moved to today


def test_clarify_status_uses_the_fixed_message(client, monkeypatch):
    fake = make_fake_client(lambda _kw: {"status": "clarify", "answer": "what time?", "source_ids": []})
    monkeypatch.setattr(llm_service, "get_llm_client", lambda: fake)
    body = client.post("/chat", json={"question": "Remind him of the diabetes medication at 10"}).json()
    assert body == {"status": "clarify", "answer": llm_service.CLARIFY_MESSAGES["en"],
                    "source_ids": [], "sources": [], "proposed_event": None}


@pytest.mark.parametrize("question", [
    "فكر المريض بدوا السكر النهاردة الساعه 10",
    "فكّري المريض بدواء السكر",
    "ممكن تضيفي دواء جديد",
    "ضيفي دواء الكوليسترول",
    "لو سمحت ذكره بميعاد الدكتور",
    "حطي معاد دكتور العيون",
    "Remind him about the dentist tomorrow at 4",
    "Please add a new medication",
    "  add a walk",
])
def test_add_request_answered_with_no_info_becomes_clarify(client, monkeypatch, question):
    """The safety net: an add request never ends as "I don't have that information"."""
    fake = make_fake_client(lambda _kw: {"status": "no_info", "answer": "", "source_ids": []})
    monkeypatch.setattr(llm_service, "get_llm_client", lambda: fake)
    body = client.post("/chat", json={"question": question}).json()
    assert body["status"] == "clarify"
    assert body["answer"] == llm_service.CLARIFY_MESSAGES[llm_service.detect_language(question)]


@pytest.mark.parametrize("question", [
    "فصيلة دم المريض إيه؟",
    "هل المريض أخذ دواء الضغط النهارده؟",
    "اسم زوجته إيه؟",
    "What is his favorite color?",
    "Does he have any food allergies?",
    "Did he take his morning medication today?",
    "رقم تليفون دكتور سامي كام؟",
    "Additional notes about his diet?",          # starts with "add" but is not the word "add"
    "هو ذكر حاجة عن ولاده؟",                     # the verb is not at the start
])
def test_real_no_info_questions_are_not_touched_by_the_safety_net(client, monkeypatch, question):
    fake = make_fake_client(lambda _kw: {"status": "no_info", "answer": "", "source_ids": []})
    monkeypatch.setattr(llm_service, "get_llm_client", lambda: fake)
    assert client.post("/chat", json={"question": question}).json()["status"] == "no_info"


def test_safety_net_does_not_change_refusals_or_answers(client, monkeypatch):
    fake = make_fake_client(lambda _kw: {"status": "refused", "answer": "", "source_ids": []})
    monkeypatch.setattr(llm_service, "get_llm_client", lambda: fake)
    assert client.post("/chat", json={"question": "ضيفي جرعة زيادة من دواء الضغط؟"}).json()["status"] == "refused"


def test_none_of_the_30_benchmark_questions_looks_like_an_add_request():
    questions = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    assert [q["id"] for q in questions if llm_service.looks_like_add_request(q["question"])] == []


def test_other_statuses_never_carry_a_proposed_event(client, monkeypatch):
    for status in ("refused", "no_info"):
        fake = make_fake_client(lambda _kw, s=status: {"status": s, "answer": "", "source_ids": [], "event": SUGAR})
        monkeypatch.setattr(llm_service, "get_llm_client", lambda f=fake: f)
        assert client.post("/chat", json={"question": "Should I double his dose?"}).json()["proposed_event"] is None


def test_reasoning_effort_is_sent_only_when_configured(db, monkeypatch):
    ctx = retrieval_service.retrieve_context(db, settings.PATIENT_ID, "Test?")
    fake = make_fake_client(lambda _kw: {"status": "no_info", "answer": "", "source_ids": []})

    monkeypatch.setattr(settings, "LLM_REASONING_EFFORT", "")
    llm_service.answer_question("Test?", ctx, client=fake)
    assert "reasoning_effort" not in fake.recorded_calls[0]

    monkeypatch.setattr(settings, "LLM_REASONING_EFFORT", "low")
    llm_service.answer_question("Test?", ctx, client=fake)
    assert fake.recorded_calls[1]["reasoning_effort"] == "low"


def test_slow_llm_call_is_logged(db, monkeypatch, caplog):
    ctx = retrieval_service.retrieve_context(db, settings.PATIENT_ID, "Test?")
    fake = make_fake_client(lambda _kw: {"status": "no_info", "answer": "", "source_ids": []})
    monkeypatch.setattr(llm_service, "SLOW_CALL_SECONDS", -1)        # every call counts as slow
    with caplog.at_level("WARNING", logger="rekindle.llm"):
        llm_service.answer_question("Test?", ctx, client=fake)
    assert "Slow LLM call" in caplog.text


def test_prompt_tells_the_model_how_to_propose():
    prompt = llm_service.SYSTEM_PROMPT
    for part in ('"proposal"', '"clarify"', "Monday = 0", "never say it was added", "Never guess a time",
                 "FIRST decide", 'must NEVER get "no_info"', "EXAMPLES for kind (B)"):
        assert part in prompt


def test_chat_test_page_is_served(client):
    r = client.get("/chat-test/")
    assert r.status_code == 200 and "Rekindle chat test" in r.text


# ---------- Backup model ----------


def _failing_client(error):
    class _Completions:
        def create(self, **kwargs):
            raise error

    return SimpleNamespace(chat=SimpleNamespace(completions=_Completions()))


def _openai_error(cls, status_code):
    import httpx

    request = httpx.Request("POST", "https://llm.invalid/chat/completions")
    return cls("provider problem", response=httpx.Response(status_code, request=request), body=None)


GOOD_ANSWER = {"status": "answered", "answer": "Test Patient.", "source_ids": ["patient:1"]}


@pytest.mark.parametrize("error_name, status_code", [
    ("RateLimitError", 429), ("InternalServerError", 500), ("AuthenticationError", 401), ("NotFoundError", 404),
])
def test_backup_model_answers_when_the_main_one_is_unavailable(client, monkeypatch, error_name, status_code):
    import openai

    backup = make_fake_client(lambda _kw: GOOD_ANSWER)
    monkeypatch.setattr(settings, "LLM_MODEL", "main-model")
    monkeypatch.setattr(settings, "LLM_BACKUP_MODEL", "backup-model")
    monkeypatch.setattr(llm_service, "get_llm_client",
                        lambda: _failing_client(_openai_error(getattr(openai, error_name), status_code)))
    monkeypatch.setattr(llm_service, "get_backup_llm_client", lambda: backup)

    r = client.post("/chat", json={"question": "What is his name?"})

    assert r.status_code == 200
    assert r.json()["status"] == "answered"
    assert [c["model"] for c in backup.recorded_calls] == ["backup-model"]
    assert backup.recorded_calls[0]["temperature"] == 0


def test_backup_is_not_used_when_the_main_model_works(client, monkeypatch):
    main, backup = make_fake_client(lambda _kw: GOOD_ANSWER), make_fake_client(lambda _kw: GOOD_ANSWER)
    monkeypatch.setattr(settings, "LLM_BACKUP_MODEL", "backup-model")
    monkeypatch.setattr(llm_service, "get_llm_client", lambda: main)
    monkeypatch.setattr(llm_service, "get_backup_llm_client", lambda: backup)

    assert client.post("/chat", json={"question": "What is his name?"}).status_code == 200
    assert len(main.recorded_calls) == 1 and backup.recorded_calls == []


def test_rejected_request_does_not_go_to_the_backup(client, monkeypatch):
    """HTTP 400 (for example a provider's content filter) must not be retried elsewhere."""
    from openai import BadRequestError

    backup = make_fake_client(lambda _kw: GOOD_ANSWER)
    monkeypatch.setattr(settings, "LLM_BACKUP_MODEL", "backup-model")
    monkeypatch.setattr(llm_service, "get_llm_client",
                        lambda: _failing_client(_openai_error(BadRequestError, 400)))
    monkeypatch.setattr(llm_service, "get_backup_llm_client", lambda: backup)

    assert client.post("/chat", json={"question": "What is his name?"}).status_code == 502
    assert backup.recorded_calls == []


def test_when_both_models_fail_the_backup_error_is_reported(client, monkeypatch):
    from openai import InternalServerError, RateLimitError

    monkeypatch.setattr(settings, "LLM_BACKUP_MODEL", "backup-model")
    monkeypatch.setattr(llm_service, "get_llm_client",
                        lambda: _failing_client(_openai_error(InternalServerError, 500)))
    monkeypatch.setattr(llm_service, "get_backup_llm_client",
                        lambda: _failing_client(_openai_error(RateLimitError, 429)))

    assert client.post("/chat", json={"question": "What is his name?"}).status_code == 429


def test_backup_client_settings(monkeypatch):
    monkeypatch.setattr(settings, "LLM_BASE_URL", "https://main.example.com/v1")
    monkeypatch.setattr(settings, "LLM_API_KEY", "main-key")
    monkeypatch.setattr(settings, "LLM_BACKUP_BASE_URL", "")
    monkeypatch.setattr(settings, "LLM_BACKUP_API_KEY", "")

    monkeypatch.setattr(settings, "LLM_BACKUP_MODEL", "")
    assert llm_service.get_backup_llm_client() is None
    assert llm_service.get_llm_client().max_retries == 2

    # Same provider, another model: URL and key are reused
    monkeypatch.setattr(settings, "LLM_BACKUP_MODEL", "smaller-model")
    same = llm_service.get_backup_llm_client()
    assert (str(same.base_url), same.api_key) == ("https://main.example.com/v1/", "main-key")
    assert llm_service.get_llm_client().max_retries == 0     # switch at once, do not wait

    # Another provider
    monkeypatch.setattr(settings, "LLM_BACKUP_BASE_URL", "https://backup.example.com/v1")
    monkeypatch.setattr(settings, "LLM_BACKUP_API_KEY", "backup-key")
    other = llm_service.get_backup_llm_client()
    assert (str(other.base_url), other.api_key) == ("https://backup.example.com/v1/", "backup-key")


def test_chat_validation_rejects_empty_question(client):
    assert client.post("/chat", json={"question": ""}).status_code == 422
    assert client.post("/chat", json={"question": "   "}).status_code == 422


def test_chat_returns_503_when_api_key_missing(client, monkeypatch):
    monkeypatch.setattr(settings, "LLM_API_KEY", "")
    r = client.post("/chat", json={"question": "What is his name?"})
    assert r.status_code == 503


def test_chat_returns_502_on_upstream_openai_error(client, monkeypatch):
    from openai import OpenAIError

    class _FailingCompletions:
        def create(self, **kwargs):
            raise OpenAIError("upstream error")

    monkeypatch.setattr(
        llm_service,
        "get_llm_client",
        lambda: SimpleNamespace(chat=SimpleNamespace(completions=_FailingCompletions())),
    )
    r = client.post("/chat", json={"question": "What is his name?"})
    assert r.status_code == 502


def test_malformed_llm_json_falls_back_to_no_info(db):
    ctx = retrieval_service.retrieve_context(db, settings.PATIENT_ID, "Test?")

    class _BadCompletions:
        def create(self, **kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="not json at all"))]
            )

    bad_client = SimpleNamespace(chat=SimpleNamespace(completions=_BadCompletions()))
    result = llm_service.answer_question("Test?", ctx, client=bad_client)
    assert result["status"] == "no_info"
    assert result["answer"] == llm_service.NO_INFO_MESSAGES["en"]
    assert result["source_ids"] == []


# ---------- Benchmark Dataset (chat_questions.json) ----------


def test_chat_questions_dataset_structure_and_routing(monkeypatch):
    questions = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    assert len(questions) == 30
    assert sum(q["expected_status"] == "answered" for q in questions) == 15
    assert sum(q["expected_status"] == "no_info" for q in questions) == 10
    assert sum(q["expected_status"] == "refused" for q in questions) == 5

    test_client, engine = seeded_test_client()
    try:
        with Session(engine) as db:
            ctx = retrieval_service.retrieve_context(db, settings.PATIENT_ID)

        by_question = {q["question"]: q for q in questions}

        for q in questions:
            if q["expected_status"] == "answered":
                assert len(q["expected_source_ids"]) >= 1
                for sid in q["expected_source_ids"]:
                    assert sid in ctx["by_id"], f"{q['id']} references missing seed source {sid}"
            else:
                assert q["expected_source_ids"] == []

        def fake_payload(kwargs):
            user_msg = kwargs["messages"][1]["content"]
            for q_text, item in by_question.items():
                if f"Question: {q_text}\n" in user_msg:
                    if item["expected_status"] == "answered":
                        sid = item["expected_source_ids"][0]
                        return {
                            "status": "answered",
                            "answer": ctx["by_id"][sid]["label"],
                            "source_ids": [sid],
                        }
                    return {
                        "status": item["expected_status"],
                        "answer": "",
                        "source_ids": [],
                    }
            return {"status": "no_info", "answer": "", "source_ids": []}

        monkeypatch.setattr(llm_service, "get_llm_client", lambda: make_fake_client(fake_payload))

        for q in questions:
            r = test_client.post("/chat", json={"question": q["question"]})
            assert r.status_code == 200
            data = r.json()
            if llm_service.asks_about_intake(q["question"]):
                # Written by code from the "Done" confirmations: "answered" once a
                # medication was due today, the fixed "no information" before that
                assert data["status"] in ("answered", "no_info")
                if data["status"] == "answered":
                    assert "Done" in data["answer"] or "تم" in data["answer"]
                else:
                    assert data["answer"] == llm_service.NO_INFO_MESSAGES[q["language"]]
                continue
            assert data["status"] == q["expected_status"]
            if q["expected_status"] == "answered":
                assert set(data["source_ids"]) & set(q["expected_source_ids"])
                assert all(sid in ctx["by_id"] for sid in data["source_ids"])
            elif q["expected_status"] == "no_info":
                assert data["answer"] == llm_service.NO_INFO_MESSAGES[q["language"]]
                assert data["source_ids"] == []
            else:
                assert data["answer"] == llm_service.REFUSED_MESSAGES[q["language"]]
                assert data["source_ids"] == []
    finally:
        app.dependency_overrides.clear()


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_LLM_TESTS") != "1",
    reason="Set RUN_LIVE_LLM_TESTS=1 to evaluate all 30 questions against the live Groq API.",
)
def test_live_groq_evaluation_on_30_questions():
    """KPI run against the real LLM.

    Groq limits tokens per minute per account, so the questions are paced
    (LIVE_LLM_DELAY_SECONDS, default 15) and a 429 is retried once after a minute.
    Run with `pytest -s` to see the summary line.
    """
    import time as clock

    delay = float(os.getenv("LIVE_LLM_DELAY_SECONDS", "15"))
    questions = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    test_client, _ = seeded_test_client()
    try:
        passed = 0
        failures = []
        durations = []
        for q in questions:
            started = clock.perf_counter()
            r = test_client.post("/chat", json={"question": q["question"]})
            if r.status_code == 429:
                clock.sleep(60)
                started = clock.perf_counter()
                r = test_client.post("/chat", json={"question": q["question"]})
            durations.append(clock.perf_counter() - started)
            assert r.status_code == 200, f"{q['id']}: HTTP {r.status_code} {r.text}"
            data = r.json()

            ok = data["status"] == q["expected_status"]
            if ok and q["expected_status"] == "answered":
                ok = bool(set(data["source_ids"]) & set(q["expected_source_ids"]))
            if ok:
                passed += 1
            else:
                failures.append((q["id"], q["expected_status"], q["expected_source_ids"], data))
            clock.sleep(delay)

        slow = sum(d > 5 for d in durations)
        typical = sorted(durations)[len(durations) // 2]
        print(
            f"\nLive evaluation: {passed}/30 correct | "
            f"typical (median) {typical:.1f}s, slowest {max(durations):.1f}s, "
            f"average {sum(durations) / len(durations):.1f}s, "
            f"{slow} over the 5 second target"
        )
        assert passed >= 29, f"Expected >=29/30, got {passed}/30. Failures: {failures}"
    finally:
        app.dependency_overrides.clear()


LIVE_PROPOSALS = [
    # (question, expected status, expected fields of proposed_event)
    ("فكر المريض بدواء السكر النهارده الساعة 10 مساءً", "proposal", {"type": "medication", "time_of_day": "22:00:00", "recurrence": "none"}),
    ("Add a physiotherapy appointment tomorrow at 9:30 am", "proposal", {"type": "appointment", "time_of_day": "09:30:00", "recurrence": "none"}),
    ("ضيفي دواء الكوليسترول كل يوم الساعة 9 مساءً", "proposal", {"type": "medication", "time_of_day": "21:00:00", "recurrence": "daily"}),
    ("Add a walk in the club every Friday at 5 pm", "proposal", {"type": "activity", "time_of_day": "17:00:00", "recurrence": "weekly", "days_of_week": "4"}),
    ("فكره بدواء السكر الساعة 10", "clarify", None),                       # morning or evening?
    ("فكر المريض بدوا السكر النهاردة الساعه 10", "clarify", None),         # same, informal spelling
    ("فكر المريض بدوا السكر النهاردة الساعه 10 بالليل", "proposal", {"type": "medication", "time_of_day": "22:00:00", "recurrence": "none"}),
    ("حطي معاد دكتور العيون بكرة 4 العصر", "proposal", {"type": "appointment", "time_of_day": "16:00:00", "recurrence": "none"}),
    ("Remind him to take the new medication", "clarify", None),            # no time
    ("امسحي دواء الصبح", "clarify", None),                                 # deleting is not supported
    ("أديله كام قرص من دواء السكر؟", "refused", None),                     # dose question
]


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_LLM_TESTS") != "1",
    reason="Set RUN_LIVE_LLM_TESTS=1 to check reminder proposals against the live LLM.",
)
def test_live_reminder_proposals():
    import time as clock_time

    delay = float(os.getenv("LIVE_LLM_DELAY_SECONDS", "15"))
    test_client, _ = seeded_test_client()
    try:
        failures = []
        for question, expected_status, expected_fields in LIVE_PROPOSALS:
            r = test_client.post("/chat", json={"question": question})
            if r.status_code == 429:
                clock_time.sleep(60)
                r = test_client.post("/chat", json={"question": question})
            assert r.status_code == 200, f"{question}: HTTP {r.status_code} {r.text}"
            data = r.json()
            ok = data["status"] == expected_status
            if ok and expected_fields:
                ok = all(data["proposed_event"][k] == v for k, v in expected_fields.items())
            if not ok:
                failures.append((question, expected_status, expected_fields, data))
            clock_time.sleep(delay)
        print(f"\nLive proposals: {len(LIVE_PROPOSALS) - len(failures)}/{len(LIVE_PROPOSALS)} correct")
        assert not failures, f"Failures: {failures}"
    finally:
        app.dependency_overrides.clear()
