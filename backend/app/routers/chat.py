"""Caregiver chatbot endpoint (owner: Member 3).

POST /chat   answer a caregiver question strictly from active stored records

The chatbot never writes to the database. When the caregiver asks it to add a
reminder it answers with status "proposal" and a checked `proposed_event`; the
reminder exists only after the caregiver confirms and the frontend sends that
object to POST /events.

It keeps no memory itself: the frontend sends the earlier turns of the
conversation in `history`, so a follow-up is understood in its context.
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from openai import OpenAIError, RateLimitError
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.routers.events import EventIn
from app.services.llm import answer_question
from app.services.retrieval import retrieve_context

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatTurn(BaseModel):
    """One earlier message: the caregiver's text, or the chatbot's answer with its status."""

    model_config = ConfigDict(str_strip_whitespace=True)

    role: Literal["user", "assistant"]
    content: str = Field(max_length=2000)
    status: Literal["answered", "no_info", "refused", "proposal", "clarify"] | None = None


class ChatIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=1000)
    # Optional: the earlier turns of this conversation, oldest first (the last few are used).
    # With it the chatbot understands a follow-up such as "الساعة 10 مساءً" or "وبكرة؟".
    history: list[ChatTurn] = Field(default_factory=list, max_length=40)
    # Older, simpler form of the same idea: only the last message, when its answer was "clarify"
    previous_question: str | None = Field(default=None, max_length=1000)


class SourceOut(BaseModel):
    """The record an answer is based on, e.g. {"type": "event", "id": 12, "label": "..."}."""

    type: Literal["event", "fact", "person", "patient"]
    id: int
    label: str


class ChatOut(BaseModel):
    status: Literal["answered", "no_info", "refused", "proposal", "clarify"]
    answer: str
    source_ids: list[str]
    sources: list[SourceOut]
    # Only with status "proposal": send it unchanged to POST /events to confirm
    proposed_event: EventIn | None = None


@router.post("", response_model=ChatOut)
def chat(body: ChatIn, db: Session = Depends(get_db)):
    context = retrieve_context(db, settings.PATIENT_ID, body.question)
    try:
        result = answer_question(
            body.question, context,
            previous_question=body.previous_question or None,
            history=[turn.model_dump() for turn in body.history],
        )
    except RuntimeError as ex:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(ex),
        ) from ex
    except RateLimitError as ex:
        # Groq's per-minute limit: tell the caller to retry instead of a generic failure
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="LLM rate limit reached, try again in a minute",
        ) from ex
    except OpenAIError as ex:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="LLM service error",
        ) from ex
    return result
