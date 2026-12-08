"""Web Push subscriptions for the patient's browser (owner: Member 2).

GET    /push/vapid-public-key   the key the frontend needs to subscribe
POST   /push/subscribe          save the patient's browser subscription
DELETE /push/subscribe          cancel the subscription
"""
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import PushSubscription
from app.routers.auth import require_caregiver
from app.services.push_sender import is_allowed_push_endpoint

router = APIRouter(prefix="/push", tags=["push"])


class SubscriptionKeys(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    p256dh: str = Field(min_length=1, max_length=255)
    auth: str = Field(min_length=1, max_length=255)


class SubscriptionIn(BaseModel):
    """Exactly what the browser produces from subscription.toJSON()."""

    model_config = ConfigDict(str_strip_whitespace=True)

    endpoint: str = Field(min_length=1, max_length=2000, pattern=r"^https://")
    keys: SubscriptionKeys

    @field_validator("endpoint")
    @classmethod
    def known_push_service(cls, v: str) -> str:
        if not is_allowed_push_endpoint(v):
            raise ValueError("endpoint is not a known browser push service (see PUSH_ALLOWED_HOSTS)")
        return v


class UnsubscribeIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    endpoint: str = Field(min_length=1, max_length=2000)


class VapidKeyOut(BaseModel):
    public_key: str


class SubscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    endpoint: str


@router.get("/vapid-public-key", response_model=VapidKeyOut)
def vapid_public_key():
    if not settings.VAPID_PUBLIC_KEY:
        raise HTTPException(status_code=503, detail="VAPID_PUBLIC_KEY is not configured")
    return {"public_key": settings.VAPID_PUBLIC_KEY}


def _save_subscription(db: Session, body: SubscriptionIn) -> PushSubscription:
    sub = db.query(PushSubscription).filter_by(endpoint=body.endpoint).first()
    if sub is None:
        sub = PushSubscription(endpoint=body.endpoint)
        db.add(sub)
    sub.patient_id = settings.PATIENT_ID
    sub.p256dh = body.keys.p256dh
    sub.auth = body.keys.auth
    db.commit()
    return sub


@router.post("/subscribe", response_model=SubscriptionOut, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(require_caregiver)])
def subscribe(body: SubscriptionIn, db: Session = Depends(get_db)):
    """Save the subscription. The same browser subscribing again only refreshes its keys.

    When AUTH_REQUIRED is true this needs the caregiver's token: the caregiver sets up the
    patient's device once, so a stranger cannot register a device and receive the reminders.
    """
    try:
        sub = _save_subscription(db, body)
    except IntegrityError:
        # The same browser subscribed twice at the same moment: the row exists now
        db.rollback()
        sub = _save_subscription(db, body)
    db.refresh(sub)
    return sub


@router.delete("/subscribe", status_code=status.HTTP_204_NO_CONTENT)
def unsubscribe(body: UnsubscribeIn, db: Session = Depends(get_db)):
    """Remove the subscription. Removing one that is already gone is not an error."""
    db.query(PushSubscription).filter_by(endpoint=body.endpoint).delete()
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
