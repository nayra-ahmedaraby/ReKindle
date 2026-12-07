"""Caregiver chatbot endpoint (owner: Member 3).

POST /chat   answer a caregiver question strictly from active stored records
"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from openai import OpenAIError
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.services.llm import answer_question
from app.services.retrieval import retrieve_context

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=1000)


class SourceOut(BaseModel):
    source_id: str
    type: str
    text: str


class ChatOut(BaseModel):
    status: Literal["answered", "no_info", "refused"]
    answer: str
    source_ids: list[str]
    sources: list[SourceOut]


@router.post("", response_model=ChatOut)
def chat(body: ChatIn, db: Session = Depends(get_db)):
    context = retrieve_context(db, settings.PATIENT_ID, body.question)
    try:
        result = answer_question(body.question, context)
    except RuntimeError as ex:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(ex),
        ) from ex
    except OpenAIError as ex:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="LLM service error",
        ) from ex
    return result
