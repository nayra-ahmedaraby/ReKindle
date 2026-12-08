import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import get_db
from app.main import app
from app.models import Base, Patient


@pytest.fixture(autouse=True)
def stable_surroundings(monkeypatch):
    """The same starting point for every test, whatever today's date is."""
    from datetime import datetime

    from app.routers import auth as auth_router
    from app.routers import events as events_router
    from app.services import scheduler as scheduler_module

    # The tests use fixed dates in December 2026: POST /events must not call them "over"
    monkeypatch.setattr(events_router, "_now", lambda: datetime(2026, 12, 1, 0, 0))
    # The made-up push service used in the tests
    monkeypatch.setattr(settings, "PUSH_ALLOWED_HOSTS", [*settings.PUSH_ALLOWED_HOSTS, "push.example.com"])
    # The developer's own .env may name a backup model; a test must never call a real LLM
    monkeypatch.setattr(settings, "LLM_BACKUP_MODEL", "")
    auth_router._failed_logins.clear()
    scheduler_module._delivered.clear()


@pytest.fixture
def session_factory():
    """A fresh in-memory database for every test, with the patient already created."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    with factory() as db:
        db.add(Patient(id=settings.PATIENT_ID, name="Test Patient"))
        db.commit()
    return factory


@pytest.fixture
def db(session_factory):
    with session_factory() as session:
        yield session


@pytest.fixture
def client(session_factory):
    def override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
