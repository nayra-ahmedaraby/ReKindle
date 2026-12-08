from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.config import settings

# check_same_thread is a SQLite-only option; other databases reject it
_connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(settings.DATABASE_URL, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
