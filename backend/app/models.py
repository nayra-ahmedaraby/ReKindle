from datetime import datetime, date, time
from app import clock
from sqlalchemy import String, Text, Boolean, ForeignKey, LargeBinary, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


class Caregiver(Base):
    __tablename__ = "caregivers"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))


class FamiliarPerson(Base):
    __tablename__ = "familiar_people"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    name: Mapped[str] = mapped_column(String(100))
    relation: Mapped[str] = mapped_column(String(50))     # son, daughter, neighbor...
    note: Mapped[str | None] = mapped_column(Text)
    # One sentence written TO the patient ("بنتك، ساكنة في الإسكندرية"). Shown under the
    # person's name when the patient's device recognises them, and in the "remember" card.
    patient_line: Mapped[str | None] = mapped_column(String(200))


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    type: Mapped[str] = mapped_column(String(20))         # appointment | medication | activity
    title: Mapped[str] = mapped_column(String(100))
    message: Mapped[str] = mapped_column(String(200))     # the text shown to the patient
    start_date: Mapped[date]
    time_of_day: Mapped[time]
    recurrence: Mapped[str] = mapped_column(String(10), default="none")  # none | daily | weekly
    days_of_week: Mapped[str | None] = mapped_column(String(20))  # for weekly: "0,2,4" (Monday = 0)
    end_date: Mapped[date | None]
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(default=clock.now)
    updated_at: Mapped[datetime] = mapped_column(default=clock.now, onupdate=clock.now)


class ApprovedFact(Base):
    __tablename__ = "approved_facts"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    text: Mapped[str] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # The caregiver ticks this for facts that are kind to show on the patient's own screen
    # (the "remember" card). Off by default: an allergy or a diagnosis stays with the caregiver.
    show_to_patient: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # The same fact written TO the patient ("بنتك منى..." rather than "بنته منى..."),
    # reviewed by the caregiver. The patient's screen shows this wording.
    patient_text: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(default=clock.now, onupdate=clock.now)


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(String(255))
    auth: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(default=clock.now)


class ReminderLog(Base):
    __tablename__ = "reminder_log"
    __table_args__ = (UniqueConstraint("event_id", "due_at"),)  # prevents sending the same reminder twice
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"))
    due_at: Mapped[datetime]
    sent_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(10))       # sent | partial | failed


class ReminderAck(Base):
    """The patient pressed "Done" on a reminder. A confirmation by the patient, not proof of intake."""
    __tablename__ = "reminder_acks"
    __table_args__ = (UniqueConstraint("event_id", "due_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"))
    due_at: Mapped[datetime]
    done_at: Mapped[datetime] = mapped_column(default=clock.now)


class FaceProfile(Base):
    """What the glasses need to recognise one familiar person: a few embeddings (numbers that
    describe the face) and one small picture. Made on the person's own phone; the video and
    the camera frames never reach the server."""
    __tablename__ = "face_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("familiar_people.id"), unique=True)
    model_version: Mapped[str] = mapped_column(String(50))   # embeddings of another model cannot be compared
    dim: Mapped[int]
    count: Mapped[int]
    embeddings: Mapped[bytes] = mapped_column(LargeBinary)    # count x dim float32, little-endian
    thumbnail: Mapped[bytes] = mapped_column(LargeBinary)     # 112 x 112 RGB
    consent_at: Mapped[datetime]
    updated_at: Mapped[datetime] = mapped_column(default=clock.now, onupdate=clock.now)


class EnrollInvite(Base):
    """A link the caregiver sends to a relative so they can record their own face.
    Only the hash of the link's token is stored. One use, and it expires."""
    __tablename__ = "enroll_invites"
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(ForeignKey("familiar_people.id"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=clock.now)
