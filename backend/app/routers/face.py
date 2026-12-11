"""Face profiles: what the relative's phone sends and what the patient's device downloads.

GET  /face-api/invites/{token}            who this link is for (the relative's page shows it)
POST /face-api/invites/{token}/profile    the relative's embeddings and one small picture
GET  /face-api/profiles                   everything the patient's device needs to recognise people

No video and no camera frame ever comes here: the relative's browser turns the
recording into embeddings on their own phone and sends only those. Recognition
runs on the patient's device, which downloads the profiles and nothing else.
"""
import base64
import binascii
import hashlib
import hmac
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app import clock
from app.config import settings
from app.database import get_db
from app.models import EnrollInvite, FaceProfile, FamiliarPerson, Patient
from app.routers.people import token_hash
from app.services import faces

router = APIRouter(prefix="/face-api", tags=["face"])


class InviteInfo(BaseModel):
    person_name: str
    relation: str
    patient_name: str | None
    model_version: str
    expires_at: datetime


class ProfileIn(BaseModel):
    model_version: str = Field(max_length=50)
    embeddings: str = Field(max_length=30_000)   # base64 of count x 512 float32 (8 x 512 x 4 bytes at most)
    thumbnail: str = Field(max_length=60_000)    # base64 of 112 x 112 RGB
    consent: bool


class ProfileSaved(BaseModel):
    person_name: str
    count: int


class ProfileOut(BaseModel):
    id: str
    name: str
    relationship: str
    line: str | None = None     # one sentence for the patient, shown under the name
    consent_at: datetime
    dim: int
    count: int
    embeddings: str
    thumbnail: str


class ProfilesOut(BaseModel):
    model_version: str
    version: str              # changes whenever the list changes: the device downloads again only then
    profiles: list[ProfileOut]


def _usable_invite(db: Session, token: str) -> EnrollInvite:
    invite = db.query(EnrollInvite).filter(EnrollInvite.token_hash == token_hash(token)).first()
    if invite is None:
        raise HTTPException(status_code=404, detail="This link is not valid")
    if invite.used_at is not None:
        raise HTTPException(status_code=410, detail="This link was already used. Ask for a new one.")
    if invite.expires_at <= clock.now():
        raise HTTPException(status_code=410, detail="This link has expired. Ask for a new one.")
    return invite


def _decode(text: str, what: str) -> bytes:
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail=f"{what} is not valid base64")


@router.get("/invites/{token}", response_model=InviteInfo)
def invite_info(token: str, db: Session = Depends(get_db)):
    invite = _usable_invite(db, token)
    person = db.get(FamiliarPerson, invite.person_id)
    patient = db.get(Patient, person.patient_id)
    return InviteInfo(
        person_name=person.name, relation=person.relation,
        patient_name=patient.name if patient else None,
        model_version=settings.FACE_MODEL_VERSION, expires_at=invite.expires_at,
    )


@router.post("/invites/{token}/profile", response_model=ProfileSaved, status_code=201)
def save_profile(token: str, body: ProfileIn, db: Session = Depends(get_db)):
    invite = _usable_invite(db, token)
    if not body.consent:
        raise HTTPException(status_code=422, detail="The person must agree to be recognised")
    if body.model_version != settings.FACE_MODEL_VERSION:
        raise HTTPException(status_code=409, detail="This page uses another face model. Reload it and record again.")
    thumbnail = _decode(body.thumbnail, "thumbnail")
    if len(thumbnail) != faces.THUMB_BYTES:
        raise HTTPException(status_code=422, detail="thumbnail must be 112 x 112 RGB")
    try:
        vectors = faces.clean(faces.unpack(_decode(body.embeddings, "embeddings")))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))

    person = db.get(FamiliarPerson, invite.person_id)
    # The same face under two names would never be named again (two equal scores fail the
    # margin rule on the glasses), so it is refused. The other person's name is not revealed.
    others = (
        db.query(FaceProfile)
        .join(FamiliarPerson, FamiliarPerson.id == FaceProfile.person_id)
        .filter(FamiliarPerson.patient_id == person.patient_id, FaceProfile.person_id != person.id,
                FaceProfile.model_version == body.model_version)
        .all()
    )
    for other in others:
        if faces.is_same_person(vectors, faces.unpack(other.embeddings, other.dim), settings.FACE_MATCH_TAU):
            raise HTTPException(
                status_code=409,
                detail="This face is already registered under another name. Ask the caregiver to check the list.",
            )

    now = clock.now()
    profile = db.query(FaceProfile).filter(FaceProfile.person_id == person.id).first()
    if profile is None:
        profile = FaceProfile(person_id=person.id)
        db.add(profile)
    profile.model_version = body.model_version
    profile.dim = faces.DIM
    profile.count = len(vectors)
    profile.embeddings = faces.pack(vectors)
    profile.thumbnail = thumbnail
    profile.consent_at = now
    profile.updated_at = now
    invite.used_at = now
    db.commit()
    return ProfileSaved(person_name=person.name, count=len(vectors))


def _check_device(key: str | None) -> None:
    if settings.FACE_DEVICE_KEY:
        if not key or not hmac.compare_digest(key.encode(), settings.FACE_DEVICE_KEY.encode()):
            raise HTTPException(status_code=401, detail="Wrong or missing device key")
    elif settings.AUTH_REQUIRED:
        raise HTTPException(status_code=503, detail="Set FACE_DEVICE_KEY in .env: sign-in is on, so profiles need a key")


@router.get("/profiles", response_model=ProfilesOut)
def profiles(x_device_key: str | None = Header(default=None), db: Session = Depends(get_db)):
    _check_device(x_device_key)
    rows = (
        db.query(FaceProfile, FamiliarPerson)
        .join(FamiliarPerson, FamiliarPerson.id == FaceProfile.person_id)
        .filter(FamiliarPerson.patient_id == settings.PATIENT_ID,
                FaceProfile.model_version == settings.FACE_MODEL_VERSION)
        .order_by(FamiliarPerson.id)
        .all()
    )
    digest = hashlib.sha256(settings.FACE_MODEL_VERSION.encode())
    out = []
    for profile, person in rows:
        digest.update(
            f"|{person.id}|{person.name}|{person.relation}|{person.patient_line or ''}|"
            f"{profile.updated_at.isoformat()}".encode()
        )
        out.append(ProfileOut(
            id=f"srv-{person.id}", name=person.name, relationship=person.relation, line=person.patient_line,
            consent_at=profile.consent_at, dim=profile.dim, count=profile.count,
            embeddings=base64.b64encode(profile.embeddings).decode(),
            thumbnail=base64.b64encode(profile.thumbnail).decode(),
        ))
    return ProfilesOut(model_version=settings.FACE_MODEL_VERSION, version=digest.hexdigest()[:16], profiles=out)
