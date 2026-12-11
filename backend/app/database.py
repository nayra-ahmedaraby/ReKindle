from sqlalchemy import create_engine, inspect, text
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


# Columns added after the first release. create_all() makes missing tables but never
# changes an existing one, so a database made by an older version gets them here.
_ADDED_COLUMNS = {
    "approved_facts": {"show_to_patient": "BOOLEAN NOT NULL DEFAULT 0", "patient_text": "TEXT"},
    "familiar_people": {"patient_line": "VARCHAR(200)"},
}


def add_missing_columns(bind) -> list[str]:
    """Add the columns an older database lacks. Returns the ones it added."""
    added = []
    inspector = inspect(bind)
    for table, columns in _ADDED_COLUMNS.items():
        if not inspector.has_table(table):
            continue
        existing = {c["name"] for c in inspector.get_columns(table)}
        for name, ddl in columns.items():
            if name not in existing:
                with bind.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
                added.append(f"{table}.{name}")
    return added
