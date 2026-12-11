"""Groq (OpenAI-compatible) LLM integration and grounding verification (owner: Member 3)."""
import json
import logging
import re
import time
from datetime import datetime, timedelta
from typing import Literal

from openai import (
    APIConnectionError,
    AuthenticationError,
    BadRequestError,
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
    "ar": "يمكنني اقتراح تذكير جديد فقط. يُرجى كتابة اسم التذكير واليوم والساعة مع تحديد صباحًا أو مساءً (مثال: فكّر المريض بدواء السكر اليوم الساعة 10 مساءً).",
    "en": "I can only propose a new reminder. Please give its name, the day and a time with am or pm (for example: remind him of the diabetes medication today at 10 pm).",
}

PAST_MESSAGES: dict[Language, str] = {
    "ar": "هذا الموعد مضى بالفعل. يُرجى كتابة يوم وساعة قادمين.",
    "en": "That time has already passed. Please give a day and time that are still ahead.",
}

# The model proposed a time but the caregiver never said morning or evening
PERIOD_MESSAGES: dict[Language, str] = {
    "ar": "هل تقصد الساعة {time} صباحًا أم مساءً؟ يُرجى كتابة الساعة مع «صباحًا» أو «مساءً».",
    "en": "Do you mean {time} in the morning or in the evening? Please write the time with am or pm.",
}
MISSING_MESSAGES: dict[Language, dict[str, str]] = {
    "ar": {"name": "ما اسم التذكير (مثلًا: دواء السكر)؟",
           "time": "في أي ساعة؟ يُرجى كتابتها مع صباحًا أو مساءً (مثال: 10 مساءً).",
           "period": "الساعة صباحًا أم مساءً؟"},
    "en": {"name": "What should the reminder be called (for example: diabetes medication)?",
           "time": "At what time? Please include am or pm (for example: 10 pm).",
           "period": "Is that time in the morning or in the evening?"},
}

# Shown with every answer built from the "Done" button
DONE_NOTES: dict[Language, str] = {
    "ar": "ملاحظة: «تم» تأكيد من {name} نفسه بالضغط على الزر، وليس دليلًا مؤكدًا على تناول الدواء.",
    "en": "Note: \"Done\" is {name}'s own tap on the button, not proof that the medication was taken.",
}

HISTORY_TURNS = 8          # how many earlier messages of the conversation the model sees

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


# "Did he take his medication?" The system never knows that (it stores schedules only),
# so such a question must never be "answered", whatever the model says.
_MEDICATION_RE = re.compile(
    r"دوا|ادوي|أدوي|علاج|حباي|حبوب|جرع|برشام|medic|\bmeds?\b|pills?\b|tablets?\b|dose|drug",
    re.IGNORECASE,
)
_INTAKE_RE = re.compile(
    r"\b(?:did|has|have|had|was|were|is|are|been)\b[^.?!]*\b(?:take|taken|took|skip|skipped|miss|missed|given|swallow(?:ed)?)\b"
    r"|(?<![\u0600-\u06FF])(?:أخد|اخد|خد|أخذ|اخذ|تناول|بلع|نسي|نسى|فوت|اتاخد|اتأخد)(?:ت|ه|ها|وا)?(?![\u0600-\u06FF])",
    re.IGNORECASE,
)


_YESTERDAY_RE = re.compile(r"امبارح|إمبارح|أمس|(?<![\u0600-\u06FF])امس(?![\u0600-\u06FF])|البارح|yesterday|last night", re.IGNORECASE)
_DAY_WORD_RE = re.compile(r"امبارح|إمبارح|أمس|البارح|النهارد|انهارد|اليوم|yesterday|today|last night", re.IGNORECASE)

# Says which half of the day a time is in. Without one, "الساعة 10" must not be guessed.
_PERIOD_RE = re.compile(
    r"صباح|الصبح|الفجر|الضهر|الظهر|العصر|المغرب|العشا|مساء|الليل|بليل|ليلا"
    r"|\d\s*(?:ص|م)(?![\u0600-\u06FF])"
    r"|\d\s*(?:am|pm|a\.m|p\.m)\b|\b(?:morning|noon|afternoon|evening|night|tonight|midnight|midday)\b"
    r"|(?<![\d-])(?:1[3-9]|2[0-3]|00?)(?::\d{2})(?!\d)"         # 24-hour clock: 13:00 ... 23:59
    r"|الساع[ةه]\s*(?:1[3-9]|2[0-3])(?!\d)",
    re.IGNORECASE,
)
_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def states_day_period(text: str) -> bool:
    """True when the text says morning/evening/am/pm (or uses the 24-hour clock)."""
    cleaned = _ARABIC_MARKS_RE.sub("", (text or "").translate(_ARABIC_DIGITS))
    return bool(_PERIOD_RE.search(cleaned))


def asks_about_intake(question: str) -> bool:
    """True when the question asks whether a medication was actually taken, skipped or missed."""
    text = _ARABIC_MARKS_RE.sub("", question or "")
    return bool(_MEDICATION_RE.search(text) and _INTAKE_RE.search(text))


# A message that only gives a name and a time ("دواء السكر اليوم الساعه 10") is the caregiver
# completing a reminder request, not a question about the records.
_TIME_HINT_RE = re.compile(
    r"الساع[ةه]\s*\d|\d\s*(?:ص|م|صباحا|مساء|مساءا|الصبح|بالليل|بليل|العصر|الضهر|الظهر)(?![\u0600-\u06FF])"
    r"|\bat\s+\d|\d\s*(?:am|pm|a\.m|p\.m)\b|\b\d{1,2}:\d{2}\b",
    re.IGNORECASE,
)
_QUESTION_RE = re.compile(
    r"[?؟]|(?<![\u0600-\u06FF])(?:كام|امتى|إمتى|ايه|إيه|فين|مين|هل|ليه|ازاي|إزاي)(?![\u0600-\u06FF])"
    r"|\b(?:when|what|who|where|why|how|which|does|do|did|is|are|was|were|can|should)\b",
    re.IGNORECASE,
)


def looks_like_reminder_details(question: str) -> bool:
    """True for a message that states a time and asks nothing ("دواء السكر اليوم الساعه 10")."""
    text = _ARABIC_MARKS_RE.sub("", question or "")
    return bool(_TIME_HINT_RE.search(text)) and not _QUESTION_RE.search(text)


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
CONVERSATION: earlier messages of the same conversation may come before the last message.
Use them to understand the last message: a short follow-up ("الساعة 10 مساءً", "وبكرة؟", "and yesterday?",
"خليها يوميًا") continues the earlier request or question. Combine it with what was said before,
and answer ONLY the last message. After a "clarify", the next message usually supplies the missing detail:
put the pieces together into one "proposal" instead of asking again for what was already given.
Earlier assistant answers are not records: facts come only from the Stored Records of the last message.

THE PATIENT: the records start with the patient's profile (name). The user may call the patient by
that name in Arabic or English spelling ("محمد" / "Mohamed"), or say "المريض", "بابا", "he", "him".
All of these mean the patient. "فكر محمد بالدوا" = "فكر المريض بالدوا". The patient's name is
never the reminder's title.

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
   Rekindle stores scheduled reminders and, in REMINDER CONFIRMATIONS, whether the patient pressed "Done" on a reminder.
   It never verifies that a medication was really taken. NEVER state or imply yourself that the patient took or did not take a medication.
   If asked whether the patient took, skipped or missed a medication, return "status": "no_info", "answer": "",
   and in "source_ids" the event id(s) of the medication asked about (or [] for all medications).
   The system itself then writes the answer from the confirmations.
   For reminders that are not medications you may report what REMINDER CONFIRMATIONS says ("Done pressed at 16:05" / no confirmation recorded), citing the event.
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
   Add "missing": a list of what is still needed, from "name" (what to remind about), "time" (no hour given), "period" (an hour without morning/evening/am/pm).
   Use "status": "clarify", "source_ids": [], "answer": "" when a request to add a reminder has no name or no time, when the time is ambiguous (for example "at 10" without morning/evening/am/pm), or when the user asks to EDIT or DELETE an existing reminder (not supported here). Never guess a time.
   An unclear request is "clarify", NOT "no_info".

EXAMPLES for kind (B):
- "فكر المريض بدوا السكر النهاردة الساعه 10 بالليل" -> "proposal" (medication, today, 22:00, recurrence "none")
- "فكر المريض بدوا السكر النهاردة الساعه 10" -> "clarify" (10 in the morning or at night?)
- "ضيفي دواء جديد للمريض" -> "clarify" (no name, no time)
- "Remind him about the dentist tomorrow at 4" -> "clarify" (4 am or 4 pm?)
- "Add a dentist appointment tomorrow at 4 pm" -> "proposal" (appointment, tomorrow's date, 16:00)
- patient named محمد, "فكر محمد بالدوا النهاردة الساعة 9 مساءً" -> "proposal" (medication, title "الدواء", today, 21:00)
- earlier: "فكر المريض بدوا السكر النهاردة الساعه 10" (answer: clarify), last message: "مساءً" -> "proposal" (دواء السكر, today, 22:00)
- earlier: "ضيف موعد دكتور الأسنان" (answer: clarify), last message: "بكرة 4 العصر" -> "proposal" (appointment, tomorrow, 16:00)"""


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


def _make_client(base_url: str, api_key: str, retries: int, timeout: float) -> OpenAI:
    kwargs: dict = {"api_key": api_key, "max_retries": retries, "timeout": timeout}
    if base_url:
        kwargs["base_url"] = base_url
    return OpenAI(**kwargs)


def get_llm_client() -> OpenAI:
    """The main OpenAI-compatible client (Groq, Azure OpenAI, ...)."""
    if not settings.LLM_API_KEY:
        raise RuntimeError("LLM_API_KEY is not configured")
    # With a backup we switch immediately instead of waiting and retrying the same model
    # and we do not wait long for a slow answer: the backup is asked after LLM_SWITCH_SECONDS
    if backup_is_configured():
        return _make_client(settings.LLM_BASE_URL, settings.LLM_API_KEY, 0, settings.LLM_SWITCH_SECONDS)
    return _make_client(settings.LLM_BASE_URL, settings.LLM_API_KEY, 2, settings.LLM_TIMEOUT_SECONDS)


def get_backup_llm_client() -> OpenAI | None:
    """The backup client, or None when LLM_BACKUP_MODEL is empty."""
    if not backup_is_configured():
        return None
    return _make_client(
        settings.LLM_BACKUP_BASE_URL or settings.LLM_BASE_URL,
        settings.LLM_BACKUP_API_KEY or settings.LLM_API_KEY,
        retries=0,
        timeout=settings.LLM_TIMEOUT_SECONDS,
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

    if not states_day_period(question):
        # The caregiver never said morning or evening, so the model guessed: ask instead
        shown = f"{event.time_of_day.hour % 12 or 12}:{event.time_of_day.minute:02d}"
        if event.time_of_day.minute == 0:
            shown = shown[:-3]
        return _fixed("clarify", PERIOD_MESSAGES[lang].format(time=shown))

    now = context.get("now") or clock.now()
    last_day = event.end_date or (event.start_date if event.recurrence == "none" else None)
    if last_day is not None and datetime.combine(last_day, event.time_of_day) <= now:
        return _fixed("clarify", PAST_MESSAGES[lang])
    if event.start_date < now.date():
        # A repeating event may not start in the past: begin today instead
        event.start_date = now.date()
        try:
            # Checked again: the weekdays must still fall before end_date
            event = EventIn.model_validate(event.model_dump())
        except ValidationError:
            return _fixed("clarify", CLARIFY_MESSAGES[lang])

    return {
        "status": "proposal",
        "answer": describe_event(event, lang),
        "source_ids": [],
        "sources": [],
        # Exactly the body to send to POST /events when the caregiver confirms
        "proposed_event": event.model_dump(mode="json"),
    }


def _clarify(raw_payload: dict, lang: Language) -> dict:
    """The generic help text, or a short specific question when the model said what is missing."""
    missing = raw_payload.get("missing")
    asks = []
    if isinstance(missing, list):
        asks = [MISSING_MESSAGES[lang][m] for m in ("name", "time", "period") if m in missing]
        if "time" in missing and "period" in missing:
            asks.remove(MISSING_MESSAGES[lang]["period"])
    return _fixed("clarify", " ".join(asks) if asks else CLARIFY_MESSAGES[lang])


def _intake_answer(raw_payload: dict, context: dict, question: str, lang: Language) -> dict:
    """Answer "did he take his medication?" from the "Done" confirmations. Written by code only."""
    now = context.get("now") or clock.now()
    day = now.date() - timedelta(days=1) if _YESTERDAY_RE.search(_ARABIC_MARKS_RE.sub("", question)) else now.date()
    due = [c for c in context.get("confirmations") or []
           if c.get("type") == "medication" and c["due_at"].date() == day]
    # Narrow to the medication the model pointed at, when it did
    cited = {s for s in raw_payload.get("source_ids") or [] if isinstance(s, str)}
    chosen = [c for c in due if f"event:{c['event_id']}" in cited]
    due = chosen or due
    if not due:
        return _fixed("no_info", NO_INFO_MESSAGES[lang])

    name = context.get("patient_name") or ("المريض" if lang == "ar" else "the patient")
    lines = []
    for c in due:
        at = c["due_at"].strftime("%H:%M")
        if c.get("done_at"):
            done = c["done_at"].strftime("%H:%M")
            lines.append(f"«{c['title']}» ({at}): ضغط {name} «تم» الساعة {done}." if lang == "ar"
                         else f"\"{c['title']}\" ({at}): {name} pressed \"Done\" at {done}.")
        else:
            lines.append(f"«{c['title']}» ({at}): لم يضغط {name} «تم» حتى الآن." if lang == "ar"
                         else f"\"{c['title']}\" ({at}): {name} has not pressed \"Done\".")
    lines.append(DONE_NOTES[lang].format(name=name))

    by_id: dict = context.get("by_id", {})
    source_ids = list(dict.fromkeys(f"event:{c['event_id']}" for c in due))
    sources = [
        {"type": by_id[s]["type"], "id": by_id[s]["id"], "label": by_id[s]["label"]} if s in by_id
        else {"type": "event", "id": int(s.split(":")[1]), "label": next(c["title"] for c in due if f"event:{c['event_id']}" == s)}
        for s in source_ids
    ]
    return {"status": "answered", "answer": "\n".join(lines), "source_ids": source_ids,
            "sources": sources, "proposed_event": None}


def verify_and_format_response(raw_payload: dict, context: dict, question: str, intake_text: str | None = None) -> dict:
    """Programmatically verify every source_id against context and enforce fixed messages.

    question is the whole pending request (the earlier messages it continues, then the
    last one). intake_text, when given, is the text checked for "did he take it?".
    """
    status = raw_payload.get("status")
    if status not in ("answered", "no_info", "refused", "proposal", "clarify"):
        status = "no_info"

    if status in ("answered", "no_info") and asks_about_intake(intake_text if intake_text is not None else question):
        # Enforced in code, not only in the prompt: the model never says a medication
        # was taken. The answer is built here from the patient's "Done" confirmations.
        return _intake_answer(raw_payload, context, intake_text if intake_text is not None else question,
                              detect_language(question))

    if status == "proposal":
        return _format_proposal(raw_payload, context, question)

    if status == "no_info" and (looks_like_add_request(question) or looks_like_reminder_details(question)):
        # Safety net: the model sometimes answers "no_info" to an add request whose time is
        # unclear. "I don't have that information" would be misleading there; ask for details.
        status = "clarify"

    if status == "clarify":
        return _clarify(raw_payload, detect_language(question))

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
    previous_question: str | None = None,
    history: list[dict] | None = None,
) -> dict:
    """Ask the model (temperature 0, JSON output), falling back to the backup model, then verify.

    history is the earlier turns of the conversation, oldest first: dicts with "role"
    ("user" / "assistant"), "content" and, for the assistant, the "status" it answered
    with. The model sees the last few, so a follow-up is understood in context.
    previous_question is the older form: only the last message, when its answer was "clarify".
    """
    turns = [t for t in (history or []) if (t.get("content") or "").strip()][-HISTORY_TURNS:]
    latest = question
    if previous_question and not turns:
        question = f"{previous_question.strip()} {question}"

    # The request still being completed: the caregiver's messages since the last answer
    # that was not "clarify", then the new one. The code checks run on all of it.
    pending: list[str] = []
    for turn in turns:
        if turn["role"] == "user":
            pending.append(turn["content"].strip())
        elif turn.get("status") != "clarify":
            pending = []
    request_text = " ".join(pending + [question])

    # "وامبارح؟" right after "هل أخد الدوا النهارده؟" is still a question about intake
    intake_text = latest
    earlier_user = [t["content"] for t in turns if t["role"] == "user"]
    if (earlier_user and not asks_about_intake(latest) and asks_about_intake(earlier_user[-1])
            and len(latest.split()) <= 4 and _DAY_WORD_RE.search(_ARABIC_MARKS_RE.sub("", latest))):
        intake_text = f"{earlier_user[-1]} {latest}"
        if not _YESTERDAY_RE.search(_ARABIC_MARKS_RE.sub("", latest)):
            intake_text = _YESTERDAY_RE.sub("", _ARABIC_MARKS_RE.sub("", earlier_user[-1])) + " " + latest

    lang = detect_language(request_text)
    lang_label = "Arabic" if lang == "ar" else "English"

    user_message = (
        f"Question language: {lang_label}\n"
        f"Question: {question}\n\n"
        f"Stored Records:\n{context.get('context_text', '')}"
    )

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for turn in turns:
        if turn["role"] == "user":
            messages.append({"role": "user", "content": turn["content"].strip()})
        else:
            messages.append({"role": "assistant", "content": json.dumps(
                {"status": turn.get("status") or "answered", "answer": turn["content"].strip()}, ensure_ascii=False)})
    messages.append({"role": "user", "content": user_message})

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
    except BadRequestError as ex:
        # Groq answers HTTP 400 "json_validate_failed" when the model wrote broken JSON.
        # That is the same case as unreadable JSON: the fixed "no information" reply.
        if "json_validate_failed" not in str(ex):
            raise
        logger.warning("The model wrote invalid JSON; answering no_info")
        return verify_and_format_response({}, context, request_text, intake_text)

    # An empty reply (no choices, or no text) is treated like unreadable JSON
    choices = getattr(completion, "choices", None) or []
    message = getattr(choices[0], "message", None) if choices else None
    raw_content = (getattr(message, "content", None) or "") if message else ""
    parsed = _extract_json_payload(raw_content)
    return verify_and_format_response(parsed, context, request_text, intake_text)


REPHRASE_PROMPT = """You rewrite one sentence. A caregiver wrote a fact ABOUT a person living with \
Alzheimer's. Rewrite it as a sentence said TO that person, in the second person, warm and simple.

Rules:
- Keep exactly the same facts. Add nothing, remove nothing, do not explain.
- Same language and dialect as the input (Egyptian Arabic stays Egyptian Arabic).
- One short sentence, or two at most. No greeting, no quotes, no emoji.
- If the patient's name is given, use it only to choose masculine or feminine wording.
- Answer with JSON only: {"patient_text": "..."}"""


def rephrase_for_patient(text: str, patient_name: str | None, client: OpenAI | None = None) -> str | None:
    """A fact about the patient, reworded to be read by the patient. None when the model's
    answer is unusable. Errors from the provider are raised to the caller."""
    user = json.dumps({"fact": text, "patient_name": patient_name}, ensure_ascii=False)
    messages = [{"role": "system", "content": REPHRASE_PROMPT}, {"role": "user", "content": user}]

    def ask(llm_client: OpenAI, model: str):
        extra = {"reasoning_effort": settings.LLM_REASONING_EFFORT} if settings.LLM_REASONING_EFFORT else {}
        return llm_client.chat.completions.create(
            model=model, temperature=0, response_format={"type": "json_object"}, messages=messages, **extra)

    try:
        completion = ask(client or get_llm_client(), settings.LLM_MODEL)
    except BACKUP_WORTHY_ERRORS:
        backup = None if client is not None else get_backup_llm_client()
        if backup is None:
            raise
        completion = ask(backup, settings.LLM_BACKUP_MODEL)

    choices = getattr(completion, "choices", None) or []
    message = getattr(choices[0], "message", None) if choices else None
    payload = _extract_json_payload((getattr(message, "content", None) or "") if message else "")
    suggestion = payload.get("patient_text") if isinstance(payload, dict) else None
    if not isinstance(suggestion, str):
        return None
    suggestion = " ".join(suggestion.split())
    if not suggestion or len(suggestion) > settings.FACT_MAX_CHARS:
        return None
    return suggestion
