"""The "remember" card on the patient's screen.

GET /remember   what the caregiver chose to show to the patient: the facts switched on
                (in the wording written for the patient) and each person's line

Open like the rest of the patient view. Nothing the caregiver did not pick reaches the
patient's screen.
"""
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import ApprovedFact, FamiliarPerson

router = APIRouter(prefix="/remember", tags=["remember"])


class RememberOut(BaseModel):
    id: str          # "fact:6" or "person:2"
    text: str


@router.get("", response_model=list[RememberOut])
def list_for_patient(db: Session = Depends(get_db)):
    facts = (
        db.query(ApprovedFact)
        .filter(
            ApprovedFact.patient_id == settings.PATIENT_ID,
            ApprovedFact.is_active.is_(True),
            ApprovedFact.show_to_patient.is_(True),
        )
        .order_by(ApprovedFact.id)
        .all()
    )
    people = (
        db.query(FamiliarPerson)
        .filter(FamiliarPerson.patient_id == settings.PATIENT_ID, FamiliarPerson.patient_line.is_not(None))
        .order_by(FamiliarPerson.id)
        .all()
    )
    # The wording written for the patient when there is one, the caregiver's own otherwise
    out = [RememberOut(id=f"fact:{f.id}", text=f.patient_text or f.text) for f in facts]
    out += [RememberOut(id=f"person:{p.id}", text=f"{p.name}: {p.patient_line}") for p in people if p.patient_line]
    return out
