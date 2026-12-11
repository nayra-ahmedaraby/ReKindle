"""The patient's "remember" card: only facts the caregiver chose reach the patient's screen."""
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, inspect, text

from app.database import add_missing_columns
from app.routers import facts as facts_router
from app.services.llm import rephrase_for_patient
from tests.test_faces import enroll


def test_new_fact_is_hidden_from_patient_by_default(client):
    r = client.post("/facts", json={"text": "Allergic to penicillin"})
    assert r.status_code == 201
    assert r.json()["show_to_patient"] is False
    assert client.get("/remember").json() == []


def test_fact_marked_for_patient_appears_with_text_only(client):
    hidden = client.post("/facts", json={"text": "Allergic to penicillin"}).json()
    shown = client.post("/facts", json={"text": "Your daughter Mona lives in Alexandria", "show_to_patient": True}).json()
    assert shown["show_to_patient"] is True
    body = client.get("/remember").json()
    assert body == [{"id": f"fact:{shown['id']}", "text": "Your daughter Mona lives in Alexandria"}]
    assert f"fact:{hidden['id']}" not in [f["id"] for f in body]


def test_edit_without_the_switch_keeps_it(client):
    fact = client.post("/facts", json={"text": "Likes mint tea", "show_to_patient": True}).json()
    r = client.put(f"/facts/{fact['id']}", json={"text": "Likes mint tea after lunch"})
    assert r.json()["show_to_patient"] is True
    assert client.get("/remember").json()[0]["text"] == "Likes mint tea after lunch"


def test_switch_can_be_turned_off_and_on(client):
    fact = client.post("/facts", json={"text": "Likes mint tea", "show_to_patient": True}).json()
    client.put(f"/facts/{fact['id']}", json={"text": "Likes mint tea", "show_to_patient": False})
    assert client.get("/remember").json() == []
    client.put(f"/facts/{fact['id']}", json={"text": "Likes mint tea", "show_to_patient": True})
    assert len(client.get("/remember").json()) == 1


def test_deactivated_fact_leaves_the_patient_screen(client):
    fact = client.post("/facts", json={"text": "Likes mint tea", "show_to_patient": True}).json()
    client.patch(f"/facts/{fact['id']}/deactivate")
    assert client.get("/remember").json() == []


def test_old_database_gets_the_new_column(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE approved_facts (id INTEGER PRIMARY KEY, patient_id INTEGER, text TEXT, "
            "is_active BOOLEAN, updated_at DATETIME)"
        ))
        conn.execute(text("INSERT INTO approved_facts (patient_id, text, is_active) VALUES (1, 'old fact', 1)"))
    assert add_missing_columns(engine) == ["approved_facts.show_to_patient", "approved_facts.patient_text"]
    assert add_missing_columns(engine) == []  # safe to run at every start
    assert "show_to_patient" in {c["name"] for c in inspect(engine).get_columns("approved_facts")}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT show_to_patient FROM approved_facts")).scalar() == 0


# ---------- the wording written for the patient ----------

def test_patient_sees_the_wording_written_for_him(client):
    fact = client.post("/facts", json={"text": "بنته منى ساكنة في الإسكندرية"}).json()
    assert fact["patient_text"] is None
    r = client.put(f"/facts/{fact['id']}", json={
        "text": fact["text"], "show_to_patient": True, "patient_text": "بنتك منى ساكنة في الإسكندرية"})
    assert r.json()["patient_text"] == "بنتك منى ساكنة في الإسكندرية"
    assert client.get("/remember").json() == [{"id": f"fact:{fact['id']}", "text": "بنتك منى ساكنة في الإسكندرية"}]
    # The chatbot's own list keeps the caregiver's wording
    assert client.get("/facts").json()[0]["text"] == "بنته منى ساكنة في الإسكندرية"


def test_editing_the_fact_keeps_the_patient_wording_and_empty_removes_it(client):
    fact = client.post("/facts", json={"text": "A", "show_to_patient": True, "patient_text": "You A"}).json()
    assert client.put(f"/facts/{fact['id']}", json={"text": "A2"}).json()["patient_text"] == "You A"
    assert client.put(f"/facts/{fact['id']}", json={"text": "A2", "patient_text": ""}).json()["patient_text"] is None
    assert client.get("/remember").json()[0]["text"] == "A2"


def fake_llm(content):
    calls = []

    class Completions:
        def create(self, **kwargs):
            calls.append(kwargs)
            if isinstance(content, Exception):
                raise content
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    return SimpleNamespace(chat=SimpleNamespace(completions=Completions()), calls=calls)


def test_rephrase_returns_the_models_sentence_and_sends_the_fact():
    llm = fake_llm(json.dumps({"patient_text": "  بنتك منى ساكنة\n في الإسكندرية "}, ensure_ascii=False))
    assert rephrase_for_patient("بنته منى ساكنة في الإسكندرية", "حسن", client=llm) == "بنتك منى ساكنة في الإسكندرية"
    sent = json.loads(llm.calls[0]["messages"][-1]["content"])
    assert sent == {"fact": "بنته منى ساكنة في الإسكندرية", "patient_name": "حسن"}


@pytest.mark.parametrize("content", ["not json", "{}", json.dumps({"patient_text": ""}),
                                     json.dumps({"patient_text": 5}), json.dumps({"patient_text": "x" * 5000})])
def test_rephrase_refuses_an_unusable_answer(content):
    assert rephrase_for_patient("A fact", None, client=fake_llm(content)) is None


def test_rephrase_endpoint_suggests_without_saving(client, monkeypatch):
    fact = client.post("/facts", json={"text": "He likes mint tea"}).json()
    monkeypatch.setattr(facts_router, "rephrase_for_patient", lambda text, name: f"You: {text}")
    r = client.post("/facts/rephrase", json={"text": "He likes mint tea"})
    assert r.status_code == 200 and r.json() == {"patient_text": "You: He likes mint tea"}
    assert client.get("/facts").json()[0]["patient_text"] is None      # nothing was saved
    assert fact["show_to_patient"] is False


def test_rephrase_endpoint_when_the_assistant_is_down_or_unusable(client, monkeypatch):
    def down(text, name):
        raise RuntimeError("no key")
    monkeypatch.setattr(facts_router, "rephrase_for_patient", down)
    assert client.post("/facts/rephrase", json={"text": "A"}).status_code == 503
    monkeypatch.setattr(facts_router, "rephrase_for_patient", lambda text, name: None)
    assert client.post("/facts/rephrase", json={"text": "A"}).status_code == 502


# ---------- a line per person ----------

def test_person_line_is_saved_shown_in_remember_and_removed(client):
    person = client.post("/people", json={"name": "منى", "relation": "بنت"}).json()
    assert person["patient_line"] is None
    r = client.put(f"/people/{person['id']}/line", json={"patient_line": "بنتك، ساكنة في الإسكندرية"})
    assert r.status_code == 200 and r.json()["patient_line"] == "بنتك، ساكنة في الإسكندرية"
    assert client.get("/remember").json() == [
        {"id": f"person:{person['id']}", "text": "منى: بنتك، ساكنة في الإسكندرية"}]
    client.put(f"/people/{person['id']}/line", json={"patient_line": ""})
    assert client.get("/people").json()[0]["patient_line"] is None
    assert client.get("/remember").json() == []


def test_person_line_can_be_given_when_adding_and_is_limited(client):
    r = client.post("/people", json={"name": "Ahmed", "relation": "son", "patient_line": "Your son"})
    assert r.json()["patient_line"] == "Your son"
    assert client.put(f"/people/{r.json()['id']}/line", json={"patient_line": "x" * 201}).status_code == 422
    assert client.put("/people/999/line", json={"patient_line": "x"}).status_code == 404


def test_line_reaches_the_patients_device_with_the_profile(client):
    person_id = enroll(client, "منى", "بنت", seed=1)
    before = client.get("/face-api/profiles").json()
    assert before["profiles"][0]["line"] is None
    client.put(f"/people/{person_id}/line", json={"patient_line": "بنتك، بتكلمك كل يوم"})
    after = client.get("/face-api/profiles").json()
    assert after["profiles"][0]["line"] == "بنتك، بتكلمك كل يوم"
    assert after["version"] != before["version"]       # so the device downloads the change
