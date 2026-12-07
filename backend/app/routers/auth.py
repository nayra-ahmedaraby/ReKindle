"""Caregiver sign-in (shared).

POST /auth/login   username + password -> a token
GET  /auth/me      who the token belongs to

When AUTH_REQUIRED=true in .env, the caregiver endpoints (events, facts, chat,
GET /schedule?date=) need the header "Authorization: Bearer <token>".
The patient view (/schedule/today, /reminders/active, /push/...) never needs it:
the patient does not sign in and types nothing.
While AUTH_REQUIRED=false (the default) everything works without a token.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Caregiver
from app.services.auth import create_token, read_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])

_bearer = HTTPBearer(auto_error=False, description="The access_token from POST /auth/login")


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime


class CaregiverOut(BaseModel):
    id: int
    username: str
    patient_id: int


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def current_caregiver(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Caregiver:
    """The signed-in caregiver, or 401."""
    if credentials is None:
        raise _unauthorized("Sign in first (POST /auth/login)")
    try:
        caregiver_id = read_token(credentials.credentials)
    except RuntimeError as ex:          # AUTH_SECRET missing
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(ex)) from ex
    caregiver = db.get(Caregiver, caregiver_id) if caregiver_id is not None else None
    if caregiver is None:
        raise _unauthorized("The token is invalid or expired, sign in again")
    return caregiver


def require_caregiver(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Caregiver | None:
    """Guards the caregiver endpoints. Does nothing while AUTH_REQUIRED is false."""
    if not settings.AUTH_REQUIRED:
        return None
    return current_caregiver(credentials, db)


@router.post("/login", response_model=TokenOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    caregiver = db.query(Caregiver).filter_by(username=body.username).first()
    # Check a hash even for an unknown username, so both cases take the same time
    stored = caregiver.password_hash if caregiver else "scrypt$AAAA$AAAA"
    if not verify_password(body.password, stored) or caregiver is None:
        raise _unauthorized("Wrong username or password")
    try:
        token, expires_at = create_token(caregiver.id)
    except RuntimeError as ex:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(ex)) from ex
    return {"access_token": token, "expires_at": expires_at}


@router.get("/me", response_model=CaregiverOut)
def me(caregiver: Caregiver = Depends(current_caregiver)):
    return {"id": caregiver.id, "username": caregiver.username, "patient_id": caregiver.patient_id}
