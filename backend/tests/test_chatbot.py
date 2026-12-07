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
    assert result["sources"][0]["text"] == "بيحب الشاي بالنعناع."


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
                            "answer": ctx["by_id"][sid]["text"],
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
    questions = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    test_client, _ = seeded_test_client()
    try:
        passed = 0
        failures = []
        for q in questions:
            r = test_client.post("/chat", json={"question": q["question"]})
            assert r.status_code == 200
            data = r.json()

            ok = data["status"] == q["expected_status"]
            if ok and q["expected_status"] == "answered":
                ok = bool(set(data["source_ids"]) & set(q["expected_source_ids"]))
            if ok:
                passed += 1
            else:
                failures.append((q["id"], q["expected_status"], q["expected_source_ids"], data))

        assert passed >= 29, f"Expected >=29/30, got {passed}/30. Failures: {failures}"
    finally:
        app.dependency_overrides.clear()
