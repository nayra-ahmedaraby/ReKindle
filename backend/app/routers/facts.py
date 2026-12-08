"""Approved facts CRUD for the caregiver (owner: Member 3).

GET   /facts                   list active approved facts
POST  /facts                   add an approved fact
PUT   /facts/{id}              edit an active approved fact
PATCH /facts/{id}/deactivate   soft-deactivate an approved fact
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import ApprovedFact

router = APIRouter(prefix="/facts", tags=["facts"])


class FactIn(BaseModel):
    """The body of POST /facts and PUT /facts/{id}."""

    model_config = ConfigDict(str_strip_whitespace=True)

    text: str = Field(min_length=1)

    @field_validator("text")
    @classmethod
    def not_too_long(cls, v: str) -> str:
        # Every fact goes into each chatbot prompt, so one huge fact would break the chat
        if len(v) > settings.FACT_MAX_CHARS:
            raise ValueError(f"A fact can be at most {settings.FACT_MAX_CHARS} characters")
        return v


class FactOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    patient_id: int
    text: str
    is_active: bool
    updated_at: datetime


def _get_active_fact(db: Session, fact_id: int) -> ApprovedFact:
    """Find an active approved fact for the patient, or raise 404."""
    fact = (
        db.query(ApprovedFact)
        .filter(
            ApprovedFact.id == fact_id,
            ApprovedFact.patient_id == settings.PATIENT_ID,
            ApprovedFact.is_active.is_(True),
        )
        .first()
    )
    if fact is None:
        raise HTTPException(status_code=404, detail="Fact not found")
    return fact


@router.get("", response_model=list[FactOut])
def list_facts(db: Session = Depends(get_db)):
    return (
        db.query(ApprovedFact)
        .filter(
            ApprovedFact.patient_id == settings.PATIENT_ID,
            ApprovedFact.is_active.is_(True),
        )
        .order_by(ApprovedFact.id)
        .all()
    )


@router.post("", response_model=FactOut, status_code=status.HTTP_201_CREATED)
def create_fact(body: FactIn, db: Session = Depends(get_db)):
    active = (
        db.query(ApprovedFact)
        .filter(ApprovedFact.patient_id == settings.PATIENT_ID, ApprovedFact.is_active.is_(True))
        .count()
    )
    if active >= settings.MAX_ACTIVE_FACTS:
        raise HTTPException(
            status_code=409,
            detail=f"There are already {settings.MAX_ACTIVE_FACTS} active facts; deactivate one first",
        )
    fact = ApprovedFact(patient_id=settings.PATIENT_ID, text=body.text)
    db.add(fact)
    db.commit()
    db.refresh(fact)
    return fact


@router.put("/{fact_id}", response_model=FactOut)
def update_fact(fact_id: int, body: FactIn, db: Session = Depends(get_db)):
    fact = _get_active_fact(db, fact_id)
    fact.text = body.text
    db.commit()
    db.refresh(fact)
    return fact


@router.patch("/{fact_id}/deactivate", response_model=FactOut)
def deactivate_fact(fact_id: int, db: Session = Depends(get_db)):
    """Soft-deactivate an approved fact so it is no longer used by the chatbot."""
    fact = _get_active_fact(db, fact_id)
    fact.is_active = False
    db.commit()
    db.refresh(fact)
    return fact
