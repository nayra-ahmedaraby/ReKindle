"""The people the patient should recognise, for the caregiver.

GET    /people                 everyone, with whether their face is registered
POST   /people                 add a person (name, relation, note)
DELETE /people/{id}            remove a person, their face data and their links
POST   /people/{id}/invite     a link to send to this person: they record their own face with it
DELETE /people/{id}/face       remove only the face data (the person can record again)
GET    /people/device-link     the address to open on the patient's device

The face is never recorded here. The caregiver sends the link; the relative opens
it on their own phone, and only the embeddings and one small picture come back.
"""
import hashlib
import secrets
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app import clock
from app.config import settings
from app.database import get_db
from app.models import EnrollInvite, FaceProfile, FamiliarPerson

router = APIRouter(prefix="/people", tags=["people"])


class PersonIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)
    relation: str = Field(min_length=1, max_length=50)
    note: str | None = Field(default=None, max_length=500)
    # Said to the patient when this person is recognised
    patient_line: str | None = Field(default=None, max_length=200)


class PersonLineIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    patient_line: str | None = Field(default=None, max_length=200)


class PersonOut(BaseModel):
    id: int
    name: str
    relation: str
    note: str | None
    patient_line: str | None
    face_registered: bool
    face_registered_at: datetime | None
    invite_pending: bool      # a link was made and is still usable


class InviteOut(BaseModel):
    url: str
    expires_at: datetime


class DeviceLinkOut(BaseModel):
    url: str
    # False when the face web app's models or runtime files are not on this server: the
    # links would open a page that cannot start, so the dashboard warns before sending one
    face_ready: bool = True


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _base_url(request: Request) -> str:
    return settings.PUBLIC_BASE_URL or str(request.base_url).rstrip("/")


def _person(db: Session, person_id: int) -> FamiliarPerson:
    person = db.get(FamiliarPerson, person_id)
    if person is None or person.patient_id != settings.PATIENT_ID:
        raise HTTPException(status_code=404, detail="Person not found")
    return person


def _out(db: Session, person: FamiliarPerson, now: datetime) -> PersonOut:
    profile = db.query(FaceProfile).filter(FaceProfile.person_id == person.id).first()
    pending = (
        db.query(EnrollInvite)
        .filter(EnrollInvite.person_id == person.id, EnrollInvite.used_at.is_(None), EnrollInvite.expires_at > now)
        .first()
    )
    return PersonOut(
        id=person.id, name=person.name, relation=person.relation, note=person.note,
        patient_line=person.patient_line,
        face_registered=profile is not None,
        face_registered_at=profile.updated_at if profile else None,
        invite_pending=pending is not None,
    )


@router.get("", response_model=list[PersonOut])
def list_people(db: Session = Depends(get_db)):
    now = clock.now()
    people = (
        db.query(FamiliarPerson)
        .filter(FamiliarPerson.patient_id == settings.PATIENT_ID)
        .order_by(FamiliarPerson.id)
        .all()
    )
    return [_out(db, p, now) for p in people]


@router.post("", response_model=PersonOut, status_code=201)
def add_person(body: PersonIn, db: Session = Depends(get_db)):
    person = FamiliarPerson(patient_id=settings.PATIENT_ID, name=body.name, relation=body.relation,
                            note=body.note or None, patient_line=body.patient_line or None)
    db.add(person)
    db.commit()
    db.refresh(person)
    return _out(db, person, clock.now())


def face_app_ready() -> bool:
    web = Path(settings.FACE_WEB_DIR)
    needed = (
        "index.html",
        "models/w600k_mbf.onnx",
        "models/blaze_face_short_range.tflite",
        "vendor/ort/ort.wasm.min.mjs",
        "vendor/mediapipe/vision_bundle.mjs",
    )
    return all((web / name).is_file() for name in needed)


# Before /{person_id}, so "device-link" is not read as an id
@router.get("/device-link", response_model=DeviceLinkOut)
def device_link(request: Request):
    """The page the patient's device opens. With FACE_DEVICE_KEY set, the key rides in the
    part after "#", which browsers never send to a server."""
    url = f"{_base_url(request)}/face/"
    if settings.FACE_DEVICE_KEY:
        url += f"#key={settings.FACE_DEVICE_KEY}"
    return DeviceLinkOut(url=url, face_ready=face_app_ready())


@router.put("/{person_id}/line", response_model=PersonOut)
def set_patient_line(person_id: int, body: PersonLineIn, db: Session = Depends(get_db)):
    """Set (or, with an empty value, remove) what the patient reads when this person is recognised."""
    person = _person(db, person_id)
    person.patient_line = body.patient_line or None
    db.commit()
    db.refresh(person)
    return _out(db, person, clock.now())


@router.delete("/{person_id}", status_code=204)
def delete_person(person_id: int, db: Session = Depends(get_db)):
    person = _person(db, person_id)
    db.query(FaceProfile).filter(FaceProfile.person_id == person.id).delete()
    db.query(EnrollInvite).filter(EnrollInvite.person_id == person.id).delete()
    db.delete(person)
    db.commit()


@router.delete("/{person_id}/face", status_code=204)
def delete_face(person_id: int, db: Session = Depends(get_db)):
    person = _person(db, person_id)
    db.query(FaceProfile).filter(FaceProfile.person_id == person.id).delete()
    db.commit()


@router.post("/{person_id}/invite", response_model=InviteOut, status_code=201)
def create_invite(person_id: int, request: Request, db: Session = Depends(get_db)):
    """A new link replaces any earlier one for this person. The link is shown once:
    the server keeps only its hash."""
    person = _person(db, person_id)
    db.query(EnrollInvite).filter(EnrollInvite.person_id == person.id).delete()
    token = secrets.token_urlsafe(32)
    invite = EnrollInvite(
        person_id=person.id, token_hash=token_hash(token),
        expires_at=clock.now() + timedelta(hours=settings.FACE_INVITE_HOURS),
    )
    db.add(invite)
    db.commit()
    return InviteOut(url=f"{_base_url(request)}/face/enroll.html?t={token}", expires_at=invite.expires_at)
