"""Caregiver sign-in, the Cairo clock and CORS settings (shared parts)."""
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import clock
from app.config import settings
from app.main import app
from app.models import Caregiver
from app.services import auth as auth_service

PASSWORD = "correct horse battery"


@pytest.fixture
def caregiver(db):
    row = Caregiver(id=1, patient_id=settings.PATIENT_ID, username="caregiver",
                    password_hash=auth_service.hash_password(PASSWORD))
    db.add(row)
    db.commit()
    return row


@pytest.fixture
def auth_on(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(settings, "AUTH_SECRET", "test-secret")


def login(client, password=PASSWORD, username="caregiver"):
    return client.post("/auth/login", json={"username": username, "password": password})


def bearer(client) -> dict:
    return {"Authorization": f"Bearer {login(client).json()['access_token']}"}


EVENT = {"type": "medication", "title": "Med", "message": "Med time",
         "start_date": "2026-12-07", "time_of_day": "20:00", "recurrence": "daily"}

CAREGIVER_CALLS = [
    ("GET", "/events", None),
    ("POST", "/events", EVENT),
    ("PUT", "/events/1", EVENT),
    ("DELETE", "/events/1", None),
    ("GET", "/facts", None),
    ("POST", "/facts", {"text": "A fact"}),
    ("PUT", "/facts/1", {"text": "A fact"}),
    ("PATCH", "/facts/1/deactivate", None),
    ("POST", "/chat", {"question": "What is his name?"}),
    ("GET", "/schedule?date=2026-12-07", None),
]


# ---------- passwords and tokens ----------


def test_password_hash_is_salted_and_verifiable():
    first, second = auth_service.hash_password(PASSWORD), auth_service.hash_password(PASSWORD)
    assert first != second and PASSWORD not in first
    assert auth_service.verify_password(PASSWORD, first)
    assert not auth_service.verify_password("wrong", first)


@pytest.mark.parametrize("stored", ["NO_PASSWORD_SET", "NO_LOGIN_IN_THIS_PHASE", "", "scrypt$x", "md5$a$b"])
def test_placeholder_hash_matches_no_password(stored):
    assert not auth_service.verify_password("anything", stored)
    assert not auth_service.verify_password("", stored)


def test_token_round_trip_tampering_and_expiry(monkeypatch, auth_on):
    token, expires_at = auth_service.create_token(7)
    assert auth_service.read_token(token) == 7
    assert expires_at - clock.now() <= timedelta(hours=settings.AUTH_TOKEN_HOURS)

    payload, signature = token.split(".")
    forged = auth_service._b64(b'{"caregiver_id": 1, "exp": "2099-01-01T00:00:00"}')
    assert auth_service.read_token(f"{forged}.{signature}") is None
    assert auth_service.read_token(payload) is None
    assert auth_service.read_token("not a token") is None

    monkeypatch.setattr(settings, "AUTH_SECRET", "another-secret")
    assert auth_service.read_token(token) is None                  # signed with the old secret

    monkeypatch.setattr(settings, "AUTH_SECRET", "test-secret")
    monkeypatch.setattr(clock, "now", lambda: expires_at)          # exactly at expiry
    assert auth_service.read_token(token) is None


# ---------- /auth ----------


def test_login_returns_a_token_that_identifies_the_caregiver(client, caregiver, auth_on):
    r = login(client)
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer" and datetime.fromisoformat(body["expires_at"]) > clock.now()
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json() == {"id": 1, "username": "caregiver", "patient_id": settings.PATIENT_ID}


@pytest.mark.parametrize("username, password", [("caregiver", "wrong"), ("nobody", PASSWORD)])
def test_login_with_wrong_details_gives_the_same_401(client, caregiver, auth_on, username, password):
    r = login(client, password=password, username=username)
    assert r.status_code == 401
    assert r.json()["detail"] == "Wrong username or password"


def test_login_is_impossible_when_no_password_was_seeded(client, db, auth_on):
    db.add(Caregiver(id=1, patient_id=settings.PATIENT_ID, username="caregiver", password_hash="NO_PASSWORD_SET"))
    db.commit()
    assert login(client, password="NO_PASSWORD_SET").status_code == 401


def test_login_without_auth_secret_returns_503(client, caregiver, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_SECRET", "")
    assert login(client).status_code == 503


def test_me_needs_a_token_even_when_auth_is_off(client, caregiver):
    assert client.get("/auth/me").status_code == 401


# ---------- protecting the caregiver endpoints ----------


@pytest.mark.parametrize("method, path, body", CAREGIVER_CALLS)
def test_caregiver_endpoints_need_a_token_when_auth_is_on(client, caregiver, auth_on, method, path, body):
    assert client.request(method, path, json=body).status_code == 401
    bad = {"Authorization": "Bearer made.up"}
    assert client.request(method, path, json=body, headers=bad).status_code == 401


def test_caregiver_endpoints_work_with_a_token(client, caregiver, auth_on):
    headers = bearer(client)
    created = client.post("/events", json=EVENT, headers=headers)
    assert created.status_code == 201
    assert len(client.get("/events", headers=headers).json()) == 1
    assert client.post("/facts", json={"text": "A fact"}, headers=headers).status_code == 201
    assert client.get("/schedule?date=2026-12-07", headers=headers).status_code == 200
    assert client.delete(f"/events/{created.json()['id']}", headers=headers).status_code == 204


@pytest.mark.parametrize("path", ["/schedule/today", "/reminders/active", "/push/vapid-public-key"])
def test_patient_view_never_needs_a_token(client, auth_on, path):
    assert client.get(path).status_code == 200


def test_push_setup_needs_the_caregiver_token_when_auth_is_on(client, caregiver, auth_on):
    """A stranger must not be able to register a device and receive the patient's reminders."""
    sub = {"endpoint": "https://push.example.com/abc", "keys": {"p256dh": "p", "auth": "a"}}
    assert client.post("/push/subscribe", json=sub).status_code == 401
    assert client.post("/reminders/test").status_code == 401
    assert client.post("/push/subscribe", json=sub, headers=bearer(client)).status_code == 201


def test_push_setup_is_open_while_auth_is_off(client):
    sub = {"endpoint": "https://push.example.com/abc", "keys": {"p256dh": "p", "auth": "a"}}
    assert client.post("/push/subscribe", json=sub).status_code == 201


def test_token_of_a_deleted_caregiver_stops_working(client, caregiver, db, auth_on):
    headers = bearer(client)
    db.delete(caregiver)
    db.commit()
    assert client.get("/events", headers=headers).status_code == 401


def test_everything_is_open_while_auth_is_off(client):
    """The default: nothing changes for the frontend until AUTH_REQUIRED is turned on."""
    assert settings.AUTH_REQUIRED is False
    assert client.get("/events").status_code == 200
    assert client.post("/events", json=EVENT).status_code == 201
    assert client.get("/facts").status_code == 200


def test_server_refuses_to_start_with_auth_on_and_no_secret(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    monkeypatch.setattr(settings, "AUTH_SECRET", "")
    with pytest.raises(RuntimeError, match="AUTH_SECRET"):
        with TestClient(app):
            pass


# ---------- seed ----------


def test_seed_stores_a_working_password_hash_only_when_one_is_set(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from sqlalchemy.pool import StaticPool
    from scripts.seed import run_seed

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    monkeypatch.setattr(settings, "CAREGIVER_PASSWORD", "")
    run_seed(engine)
    with Session(engine) as db:
        assert db.query(Caregiver).one().password_hash == "NO_PASSWORD_SET"

    monkeypatch.setattr(settings, "CAREGIVER_PASSWORD", PASSWORD)
    monkeypatch.setattr(settings, "CAREGIVER_USERNAME", "nayra")
    run_seed(engine)
    with Session(engine) as db:
        row = db.query(Caregiver).one()
        assert row.username == "nayra" and PASSWORD not in row.password_hash
        assert auth_service.verify_password(PASSWORD, row.password_hash)


# ---------- the Cairo clock ----------


def test_clock_is_cairo_time_whatever_the_machine_zone_is():
    from datetime import timezone
    from zoneinfo import ZoneInfo

    utc_now = datetime.now(timezone.utc)
    expected = utc_now.astimezone(ZoneInfo("Africa/Cairo")).replace(tzinfo=None)
    now = clock.now()
    assert now.tzinfo is None
    assert abs(now - expected) < timedelta(seconds=5)
    assert clock.today() == now.date()


def test_clock_falls_back_to_the_machine_clock_when_the_zone_is_unknown(monkeypatch):
    monkeypatch.setattr(settings, "TIMEZONE", "Not/AZone")
    assert clock._load_zone() is None
    monkeypatch.setattr(clock, "_ZONE", None)
    assert abs(clock.now() - datetime.now()) < timedelta(seconds=5)


def test_schedule_today_uses_the_cairo_date(client, monkeypatch):
    """Just after midnight in Cairo the schedule is already the new day's."""
    client.post("/events", json={**EVENT, "start_date": "2026-12-08", "recurrence": "none"})
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 7, 23, 59))
    assert client.get("/schedule/today").json() == []
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 8, 0, 1))
    assert len(client.get("/schedule/today").json()) == 1


# ---------- CORS ----------


def test_cors_origins_setting_is_a_list():
    assert settings.CORS_ORIGINS == ["*"]


def test_cors_headers_are_sent_to_the_frontend(client):
    r = client.get("/schedule/today", headers={"Origin": "http://localhost:5173"})
    assert r.headers["access-control-allow-origin"] == "*"
