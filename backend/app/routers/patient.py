"""The patient's profile for the caregiver (shared).

GET /patient   the patient's profile
PUT /patient   set the patient's name (creates the profile if the seed never ran)

The chatbot reads the name from here, so the caregiver can write
"فكر محمد بالدوا" or "Did Mohamed take his medication?".
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Patient

router = APIRouter(prefix="/patient", tags=["patient"])


class PatientIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)


class PatientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


@router.get("", response_model=PatientOut)
def get_patient(db: Session = Depends(get_db)):
    patient = db.get(Patient, settings.PATIENT_ID)
    if patient is None:
        raise HTTPException(status_code=404, detail="No patient profile yet: use PUT /patient or run the seed")
    return patient


@router.put("", response_model=PatientOut)
def set_patient(body: PatientIn, db: Session = Depends(get_db)):
    patient = db.get(Patient, settings.PATIENT_ID)
    if patient is None:
        patient = Patient(id=settings.PATIENT_ID, name=body.name)
        db.add(patient)
    else:
        patient.name = body.name
    db.commit()
    db.refresh(patient)
    return patient
