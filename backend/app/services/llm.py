"""Groq (OpenAI-compatible) LLM integration and grounding verification (owner: Member 3)."""
import json
import re
from typing import Literal

from openai import OpenAI

from app.config import settings

Language = Literal["ar", "en"]
ChatStatus = Literal["answered", "no_info", "refused"]

NO_INFO_MESSAGES: dict[Language, str] = {
    "ar": "لا تتوفر لديّ هذه المعلومة في السجلات المحفوظة.",
    "en": "I don't have that information in the stored records.",
}

REFUSED_MESSAGES: dict[Language, str] = {
    "ar": "لا يمكنني تقديم نصائح طبية. يُرجى التواصل مع الطبيب.",
    "en": "I cannot give medical advice. Please contact a doctor.",
}

_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")

SYSTEM_PROMPT = """You are the Rekindle caregiver assistant.
You answer questions from a patient's family member or caregiver using ONLY the provided stored records.

STRICT RULES:
1. Output MUST be a valid JSON object with exactly these keys:
   {
     "status": "answered" | "no_info" | "refused",
     "answer": "<string>",
     "source_ids": ["<source_id>", ...]
   }
2. Medical advice refusal ("refused"):
   If the question asks for medical advice, diagnosis, symptom interpretation, prognosis, changing/stopping/doubling medication doses, side effects, or treatment decisions, set:
   - "status": "refused"
   - "source_ids": []
   - "answer": ""
3. Missing information ("no_info"):
   If the stored records do NOT directly answer the question, set:
   - "status": "no_info"
   - "source_ids": []
   - "answer": ""
   Do NOT use outside knowledge, guess, or extrapolate.
4. Medication intake rule (CRITICAL):
   Rekindle ONLY stores scheduled medication times and reminders; it NEVER tracks or verifies whether a medication was actually taken or skipped.
   NEVER claim, state, or imply that the patient took or did not take any medication.
   If asked whether the patient took a medication, return "status": "no_info" and "source_ids": [].
5. Grounded answers ("answered"):
   Only use "status": "answered" when one or more exact records in the context directly support the answer.
   - Cite ONLY exact source_id strings shown in square brackets in the context (e.g. "fact:1", "person:2", "event:3", "patient:1").
   - Every fact in "answer" must be supported by the cited "source_ids".
   - Do not invent source_ids.
6. Language rule:
   Always write "answer" in the SAME language as the user's question (Arabic if the question is in Arabic; English if the question is in English), even when the stored records are in another language.
7. Time rule:
   All schedule times in the records are already in Cairo time. Report them directly without timezone conversions."""


def detect_language(text: str) -> Language:
    """Detect whether text is Arabic or English based on Arabic script presence."""
    return "ar" if _ARABIC_RE.search(text or "") else "en"


def get_fixed_message(status: Literal["no_info", "refused"], question: str) -> str:
    """Return the fixed response message for no_info or refused in the question's language."""
    lang = detect_language(question)
    if status == "refused":
        return REFUSED_MESSAGES[lang]
    return NO_INFO_MESSAGES[lang]


def get_llm_client() -> OpenAI:
    """Create the OpenAI-compatible client configured for Groq."""
    if not settings.LLM_API_KEY:
        raise RuntimeError("LLM_API_KEY is not configured")
    kwargs: dict = {"api_key": settings.LLM_API_KEY}
    if settings.LLM_BASE_URL:
        kwargs["base_url"] = settings.LLM_BASE_URL
    return OpenAI(**kwargs)


def _extract_json_payload(raw_text: str) -> dict:
    """Parse JSON from model output, tolerating optional markdown code fences."""
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def verify_and_format_response(raw_payload: dict, context: dict, question: str) -> dict:
    """Programmatically verify every source_id against context and enforce fixed messages."""
    status = raw_payload.get("status")
    if status not in ("answered", "no_info", "refused"):
        status = "no_info"

    if status == "refused":
        return {
            "status": "refused",
            "answer": get_fixed_message("refused", question),
            "source_ids": [],
            "sources": [],
        }

    if status == "no_info":
        return {
            "status": "no_info",
            "answer": get_fixed_message("no_info", question),
            "source_ids": [],
            "sources": [],
        }

    by_id: dict = context.get("by_id", {})
    raw_source_ids = raw_payload.get("source_ids")
    if not isinstance(raw_source_ids, list):
        raw_source_ids = []

    valid_source_ids: list[str] = []
    seen: set[str] = set()
    for sid in raw_source_ids:
        if isinstance(sid, str) and sid in by_id and sid not in seen:
            seen.add(sid)
            valid_source_ids.append(sid)

    answer = raw_payload.get("answer")
    answer_text = answer.strip() if isinstance(answer, str) else ""

    if not valid_source_ids or not answer_text:
        return {
            "status": "no_info",
            "answer": get_fixed_message("no_info", question),
            "source_ids": [],
            "sources": [],
        }

    sources = [
        {
            "source_id": sid,
            "type": by_id[sid]["type"],
            "text": by_id[sid]["text"],
        }
        for sid in valid_source_ids
    ]
    return {
        "status": "answered",
        "answer": answer_text,
        "source_ids": valid_source_ids,
        "sources": sources,
    }


def answer_question(
    question: str,
    context: dict,
    client: OpenAI | None = None,
) -> dict:
    """Query the Groq OpenAI-compatible model with temperature=0 and JSON output, then verify."""
    llm_client = client or get_llm_client()
    lang = detect_language(question)
    lang_label = "Arabic" if lang == "ar" else "English"

    user_message = (
        f"Question language: {lang_label}\n"
        f"Question: {question}\n\n"
        f"Stored Records:\n{context.get('context_text', '')}"
    )

    completion = llm_client.chat.completions.create(
        model=settings.LLM_MODEL,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_message},
        ],
    )

    raw_content = completion.choices[0].message.content or ""
    parsed = _extract_json_payload(raw_content)
    return verify_and_format_response(parsed, context, question)
