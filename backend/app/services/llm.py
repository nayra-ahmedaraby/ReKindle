"""Groq (OpenAI-compatible) LLM integration and grounding verification (owner: Member 3)."""
import json
import logging
import re
import time
from datetime import datetime
from typing import Literal

from openai import (
    APIConnectionError,
    AuthenticationError,
    InternalServerError,
    NotFoundError,
    OpenAI,
    PermissionDeniedError,
    RateLimitError,
)

from pydantic import ValidationError

from app import clock
from app.config import settings
from app.routers.events import EventIn

logger = logging.getLogger("rekindle.llm")

LLM_TIMEOUT_SECONDS = 20
SLOW_CALL_SECONDS = 3

# Problems with the provider itself: worth asking the backup model.
# A rejected request (HTTP 400, for example a provider's content filter) is NOT in
# this list on purpose, so the backup is never used to get around a refusal.
BACKUP_WORTHY_ERRORS = (
    RateLimitError,
    APIConnectionError,         # includes timeouts
    InternalServerError,
    AuthenticationError,
    PermissionDeniedError,
    NotFoundError,              # wrong model or deployment name
)

Language = Literal["ar", "en"]
ChatStatus = Literal["answered", "no_info", "refused", "proposal", "clarify"]

NO_INFO_MESSAGES: dict[Language, str] = {
    "ar": "لا تتوفر لديّ هذه المعلومة في السجلات المحفوظة.",
    "en": "I don't have that information in the stored records.",
}

REFUSED_MESSAGES: dict[Language, str] = {
    "ar": "لا يمكنني تقديم نصائح طبية. يُرجى التواصل مع الطبيب.",
    "en": "I cannot give medical advice. Please contact a doctor.",
}

# Shown when the caregiver asks to add a reminder but something is missing or unclear
CLARIFY_MESSAGES: dict[Language, str] = {
    "ar": "يمكنني اقتراح تذكير جديد فقط. يُرجى كتابة اسم التذكير واليوم والساعة بوضوح (مثال: دواء السكر اليوم الساعة 10 مساءً).",
    "en": "I can only propose a new reminder. Please give its name, the day and a clear time (for example: diabetes medication today at 10 pm).",
}

PAST_MESSAGES: dict[Language, str] = {
    "ar": "هذا الموعد مضى بالفعل. يُرجى كتابة يوم وساعة قادمين.",
    "en": "That time has already passed. Please give a day and time that are still ahead.",
}

_TYPE_NAMES = {
    "ar": {"medication": "دواء", "appointment": "موعد", "activity": "نشاط"},
    "en": {"medication": "medication", "appointment": "appointment", "activity": "activity"},
}
_DAY_NAMES = {
    "ar": ["الإثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}

_ARABIC_RE = re.compile(r"[\u0600-\u06FF]")

# A message that opens with one of these is a request to add a reminder, not a question.
# Used only as a safety net: see verify_and_format_response().
_ARABIC_MARKS_RE = re.compile(r"[\u064B-\u0652\u0640]")          # diacritics and tatweel
_ADD_REQUEST_RE = re.compile(
    r"^\s*(?:(?:من فضلك|لو سمحت|لو سمحتي|ممكن|عايزة|عايز|please|can you|could you)\s+)?"
    r"(?:تضيف|تضيفي|تفكري|تفكريه|تذكري|تذكريه|تحطي|تسجلي|فكر|فكري|فكره|فكريه|ذكر|ذكري|ذكره|ذكريه|ضيف|ضيفي|اضيف|اضف|أضف|أضيفي|سجل|سجلي|حط|حطي|"
    r"اعمل تذكير|اعملي تذكير|remind|add|schedule|set|create)(?:\s|$)",
    re.IGNORECASE,
)


def looks_like_add_request(question: str) -> bool:
    """True when the message starts like a command to add or remind ("فكر المريض ...", "Add ...")."""
    return bool(_ADD_REQUEST_RE.match(_ARABIC_MARKS_RE.sub("", question or "")))

SYSTEM_PROMPT = """You are the Rekindle caregiver assistant.
You answer questions from a patient's family member or caregiver using ONLY the provided stored records.

FIRST decide what kind of message the user wrote:
(A) a QUESTION about the patient's stored records -> use rules 2 to 7.
(B) a REQUEST to add, schedule or remind (a command, usually starting with a verb such as:
    فكّر / فكري، ذكّر / ذكري، ضيف / ضيفي، سجّل، حط / حطي، اعمل تذكير، add, remind, schedule, set, create)
    -> use rules 8 and 9 ONLY. A message of kind (B) must NEVER get "no_info" or "answered",
    even when the thing it names is not in the records: it is new, that is the point.
Users write informal Egyptian Arabic with spelling variations (for example "دوا" = "دواء",
"الساعه" = "الساعة", "النهاردة" = "النهارده" = today). Read through them.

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
3. Missing information ("no_info"), for QUESTIONS only:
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
   - Cite ONLY exact source_id strings from the context (e.g. "fact:1", "person:2", "event:3", "patient:1").
   - Schedule lines look like "2026-12-08 Tue 20:00 -> event:3": the event with that id happens at that date and time. Its title and details are in the ACTIVE EVENTS section; cite it as "event:3".
   - Every fact in "answer" must be supported by the cited "source_ids".
   - Do not invent source_ids.
   - "answered" is ONLY for questions. A request to add or schedule something is never "answered" (see rule 8).
6. Language rule:
   Always write "answer" in the SAME language as the user's question (Arabic if the question is in Arabic; English if the question is in English), even when the stored records are in another language.
7. Time rule:
   All schedule times in the records are already in Cairo time. Report them directly without timezone conversions.
8. Adding a reminder ("proposal"):
   If the user asks to ADD, schedule, or remind the patient of a NEW medication time, appointment, or activity, do not answer; propose it:
   - "status": "proposal"
   - "source_ids": []
   - "answer": ""
   - "event": {
       "type": "medication" | "appointment" | "activity",
       "title": "<short name, in the user's language>",
       "message": "<short calm sentence shown to the patient at that time, in the user's language, e.g. 'وقت دواء السكر'>",
       "start_date": "YYYY-MM-DD",
       "time_of_day": "HH:MM",          (24-hour clock)
       "recurrence": "none" | "daily" | "weekly",
       "days_of_week": null | "0,2,4",  (weekly only; Monday = 0 ... Sunday = 6)
       "end_date": null | "YYYY-MM-DD"
     }
   - Work out dates from the "Current Cairo date" in the records. If no day is stated, use today's date. Use "none" unless the user clearly says it repeats.
   - You only PROPOSE. Nothing is saved until the user confirms, so never say it was added.
   - This is scheduling, not medical advice: a time for a medication the user names is allowed. Questions about what dose to give, or whether to give, change or stop a medication, are still "refused".
9. Unclear requests ("clarify"):
   Use "status": "clarify", "source_ids": [], "answer": "" when a request to add a reminder has no name or no time, when the time is ambiguous (for example "at 10" without morning/evening/am/pm), or when the user asks to EDIT or DELETE an existing reminder (not supported here). Never guess a time.
   An unclear request is "clarify", NOT "no_info".

EXAMPLES for kind (B):
- "فكر المريض بدوا السكر النهاردة الساعه 10 بالليل" -> "proposal" (medication, today, 22:00, recurrence "none")
- "فكر المريض بدوا السكر النهاردة الساعه 10" -> "clarify" (10 in the morning or at night?)
- "ضيفي دواء جديد للمريض" -> "clarify" (no name, no time)
- "Remind him about the dentist tomorrow at 4" -> "clarify" (4 am or 4 pm?)
- "Add a dentist appointment tomorrow at 4 pm" -> "proposal" (appointment, tomorrow's date, 16:00)"""


def detect_language(text: str) -> Language:
    """Detect whether text is Arabic or English based on Arabic script presence."""
    return "ar" if _ARABIC_RE.search(text or "") else "en"


def get_fixed_message(status: Literal["no_info", "refused"], question: str) -> str:
    """Return the fixed response message for no_info or refused in the question's language."""
    lang = detect_language(question)
    if status == "refused":
        return REFUSED_MESSAGES[lang]
    return NO_INFO_MESSAGES[lang]


def backup_is_configured() -> bool:
    return bool(settings.LLM_BACKUP_MODEL)


def _make_client(base_url: str, api_key: str, retries: int) -> OpenAI:
    kwargs: dict = {"api_key": api_key, "max_retries": retries, "timeout": LLM_TIMEOUT_SECONDS}
    if base_url:
        kwargs["base_url"] = base_url
    return OpenAI(**kwargs)


def get_llm_client() -> OpenAI:
    """The main OpenAI-compatible client (Groq, Azure OpenAI, ...)."""
    if not settings.LLM_API_KEY:
        raise RuntimeError("LLM_API_KEY is not configured")
    # With a backup we switch immediately instead of waiting and retrying the same model
    retries = 0 if backup_is_configured() else 2
    return _make_client(settings.LLM_BASE_URL, settings.LLM_API_KEY, retries)


def get_backup_llm_client() -> OpenAI | None:
    """The backup client, or None when LLM_BACKUP_MODEL is empty."""
    if not backup_is_configured():
        return None
    return _make_client(
        settings.LLM_BACKUP_BASE_URL or settings.LLM_BASE_URL,
        settings.LLM_BACKUP_API_KEY or settings.LLM_API_KEY,
        retries=1,
    )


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


def _fixed(status: str, message: str) -> dict:
    return {"status": status, "answer": message, "source_ids": [], "sources": [], "proposed_event": None}


def describe_event(event: EventIn, lang: Language) -> str:
    """The confirmation text, written by code from the checked event (never by the model)."""
    kind = _TYPE_NAMES[lang][event.type]
    time_str = event.time_of_day.strftime("%H:%M")
    start = event.start_date.isoformat()
    start_day = _DAY_NAMES[lang][event.start_date.weekday()]
    days = [_DAY_NAMES[lang][int(d)] for d in (event.days_of_week or "").split(",") if d]
    if lang == "ar":
        if event.recurrence == "daily":
            when = f"يوميًا ابتداءً من {start}"
        elif event.recurrence == "weekly":
            when = f"أسبوعيًا كل {' و'.join(days)} ابتداءً من {start}"
        else:
            when = f"مرة واحدة يوم {start_day} {start}"
        until = f" حتى {event.end_date.isoformat()}" if event.end_date else ""
        return (
            f"اقتراح تذكير جديد ({kind}): «{event.title}»، {when}{until}، الساعة {time_str}. "
            f"النص الذي سيظهر للمريض: «{event.message}». "
            "لم يُحفظ بعد؛ يُرجى التأكيد لإضافته."
        )
    if event.recurrence == "daily":
        when = f"every day starting {start}"
    elif event.recurrence == "weekly":
        when = f"every {' and '.join(days)} starting {start}"
    else:
        when = f"once on {start_day} {start}"
    until = f" until {event.end_date.isoformat()}" if event.end_date else ""
    return (
        f"Proposed new reminder ({kind}): \"{event.title}\", {when}{until}, at {time_str}. "
        f"Text shown to the patient: \"{event.message}\". "
        "It is not saved yet; please confirm to add it."
    )


def _format_proposal(raw_payload: dict, context: dict, question: str) -> dict:
    """Check the model's proposed event with the same rules as POST /events."""
    lang = detect_language(question)
    try:
        event = EventIn.model_validate(raw_payload.get("event"))
    except ValidationError:
        return _fixed("clarify", CLARIFY_MESSAGES[lang])

    now = context.get("now") or clock.now()
    last_day = event.end_date or (event.start_date if event.recurrence == "none" else None)
    if last_day is not None and datetime.combine(last_day, event.time_of_day) <= now:
        return _fixed("clarify", PAST_MESSAGES[lang])
    if event.start_date < now.date():
        # A repeating event may not start in the past: begin today instead
        event.start_date = now.date()

    return {
        "status": "proposal",
        "answer": describe_event(event, lang),
        "source_ids": [],
        "sources": [],
        # Exactly the body to send to POST /events when the caregiver confirms
        "proposed_event": event.model_dump(mode="json"),
    }


def verify_and_format_response(raw_payload: dict, context: dict, question: str) -> dict:
    """Programmatically verify every source_id against context and enforce fixed messages."""
    status = raw_payload.get("status")
    if status not in ("answered", "no_info", "refused", "proposal", "clarify"):
        status = "no_info"

    if status == "proposal":
        return _format_proposal(raw_payload, context, question)

    if status == "no_info" and looks_like_add_request(question):
        # Safety net: the model sometimes answers "no_info" to an add request whose time is
        # unclear. "I don't have that information" would be misleading there; ask for details.
        status = "clarify"

    if status == "clarify":
        return _fixed("clarify", CLARIFY_MESSAGES[detect_language(question)])

    if status == "refused":
        return {
            "status": "refused",
            "answer": get_fixed_message("refused", question),
            "source_ids": [],
            "sources": [],
            "proposed_event": None,
        }

    if status == "no_info":
        return {
            "status": "no_info",
            "answer": get_fixed_message("no_info", question),
            "source_ids": [],
            "sources": [],
            "proposed_event": None,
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
            "proposed_event": None,
        }

    # The shape agreed with the frontend in the README: {"type", "id", "label"}
    sources = [
        {
            "type": by_id[sid]["type"],
            "id": by_id[sid]["id"],
            "label": by_id[sid]["label"],
        }
        for sid in valid_source_ids
    ]
    return {
        "status": "answered",
        "answer": answer_text,
        "source_ids": valid_source_ids,
        "sources": sources,
        "proposed_event": None,
    }


def answer_question(
    question: str,
    context: dict,
    client: OpenAI | None = None,
) -> dict:
    """Ask the model (temperature 0, JSON output), falling back to the backup model, then verify."""
    lang = detect_language(question)
    lang_label = "Arabic" if lang == "ar" else "English"

    user_message = (
        f"Question language: {lang_label}\n"
        f"Question: {question}\n\n"
        f"Stored Records:\n{context.get('context_text', '')}"
    )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message},
    ]

    def ask(llm_client: OpenAI, model: str):
        extra = {}
        if settings.LLM_REASONING_EFFORT:
            # Reasoning models (Groq's gpt-oss) think before answering; "low" is much faster
            extra["reasoning_effort"] = settings.LLM_REASONING_EFFORT
        started = time.perf_counter()
        try:
            return llm_client.chat.completions.create(
                model=model,
                temperature=0,
                response_format={"type": "json_object"},
                messages=messages,
                **extra,
            )
        finally:
            took = time.perf_counter() - started
            if took > SLOW_CALL_SECONDS:
                # Shown in the server terminal, to tell a slow model from a rate-limit wait
                logger.warning("Slow LLM call: %.1f s with model %s", took, model)

    try:
        completion = ask(client or get_llm_client(), settings.LLM_MODEL)
    except BACKUP_WORTHY_ERRORS as ex:
        # An explicitly passed client (tests, scripts) never switches to the backup
        backup = None if client is not None else get_backup_llm_client()
        if backup is None:
            raise
        logger.warning("Main LLM failed (%s); asking the backup model %s",
                       type(ex).__name__, settings.LLM_BACKUP_MODEL)
        completion = ask(backup, settings.LLM_BACKUP_MODEL)

    raw_content = completion.choices[0].message.content or ""
    parsed = _extract_json_payload(raw_content)
    return verify_and_format_response(parsed, context, question)
