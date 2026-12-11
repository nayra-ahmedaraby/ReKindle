"""Checks every fix from FIXES.md against a RUNNING server, one line per point.

1. Start the server in one terminal:   uvicorn app.main:app
2. In another terminal (backend folder): python -m scripts.check_fixes

Options:
  --url http://localhost:8000     where the server is
  --token <access_token>          needed only when AUTH_REQUIRED=true (from POST /auth/login)
  --no-chat                       skip the chatbot points (they call the real LLM)

It uses the real database: everything it creates (events, facts, one push
subscription) is removed again at the end. Uses only the standard library.
"""
import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

if hasattr(sys.stdout, "reconfigure"):          # Arabic text in the Windows terminal
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

args = None
results: list[tuple[str, str, str]] = []        # (PASS | FAIL | SKIP, point, detail)
created_events: list[int] = []
created_facts: list[int] = []
created_people: list[int] = []
done_title = ""          # the test medication the script pressed "Done" on


def call(method: str, path: str, body=None) -> tuple[int, object]:
    """Returns (status code, parsed JSON or text). Status 0 means the server is not reachable."""
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if args.token:
        headers["Authorization"] = f"Bearer {args.token}"
    request = urllib.request.Request(args.url.rstrip("/") + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as ex:
        status, raw = ex.code, ex.read()
    except (urllib.error.URLError, OSError):
        return 0, None
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, raw.decode("utf-8", "replace")


def record(ok: bool | None, point: str, detail: str = "") -> None:
    state = "SKIP" if ok is None else ("PASS" if ok else "FAIL")
    results.append((state, point, detail))
    print(f"[{state}] {point}" + (f"  ->  {detail}" if detail else ""))


def expect_status(point: str, method: str, path: str, body, wanted: int) -> object:
    status, data = call(method, path, body)
    if status == 401:
        record(None, point, "the server asks for sign-in: run again with --token")
    else:
        record(status == wanted, point, f"expected {wanted}, got {status}")
    return data if status == wanted else None


def event(**changes) -> dict:
    base = {"type": "activity", "title": "check_fixes test", "message": "check_fixes test",
            "start_date": (date.today() + timedelta(days=30)).isoformat(), "time_of_day": "03:33",
            "recurrence": "none"}
    return {**base, **changes}


def check_events() -> None:
    print("\n--- Events ---")
    made = expect_status("A normal future event is accepted", "POST", "/events", event(), 201)
    if made:
        created_events.append(made["id"])
    expect_status("A one-time event in the past is refused", "POST", "/events",
                  event(start_date="2020-01-01"), 422)
    expect_status("A repeating event whose end_date has passed is refused", "POST", "/events",
                  event(recurrence="daily", start_date="2020-01-01", end_date="2020-02-01"), 422)

    # A weekly event on one weekday, in a 3-day range that does not contain that weekday
    start = date.today() + timedelta(days=30)
    missing_day = (start.weekday() + 4) % 7
    never = event(recurrence="weekly", days_of_week=str(missing_day), start_date=start.isoformat(),
                  end_date=(start + timedelta(days=2)).isoformat())
    expect_status("A weekly event whose day never comes before end_date is refused", "POST", "/events", never, 422)
    fine = expect_status("The same weekly event with a matching day is accepted", "POST", "/events",
                         {**never, "days_of_week": str(start.weekday())}, 201)
    if fine:
        created_events.append(fine["id"])
    if made:
        expect_status("An existing event can still be edited", "PUT", f"/events/{made['id']}",
                      event(title="check_fixes renamed"), 200)


def check_facts() -> None:
    print("\n--- Facts ---")
    made = expect_status("A short fact is accepted", "POST", "/facts", {"text": "check_fixes test fact"}, 201)
    if made:
        created_facts.append(made["id"])
    expect_status("A fact longer than the limit is refused", "POST", "/facts", {"text": "x" * 5000}, 422)


def check_push() -> None:
    print("\n--- Push subscriptions ---")
    keys = {"p256dh": "check", "auth": "check"}
    for label, endpoint in [
        ("an http:// address", "http://fcm.googleapis.com/fcm/send/check_fixes"),
        ("localhost", "https://localhost/check_fixes"),
        ("a private network address", "https://10.0.0.5/check_fixes"),
        ("the cloud metadata address", "https://169.254.169.254/latest/meta-data"),
        ("an unknown website", "https://example.org/check_fixes"),
    ]:
        expect_status(f"Subscribing with {label} is refused", "POST", "/push/subscribe",
                      {"endpoint": endpoint, "keys": keys}, 422)
    real = "https://fcm.googleapis.com/fcm/send/check_fixes_test_only"
    if expect_status("Subscribing with a real push service address is accepted", "POST", "/push/subscribe",
                     {"endpoint": real, "keys": keys}, 201):
        call("DELETE", "/push/subscribe", {"endpoint": real})

    # With sign-in on, a stranger (no token) must not be able to subscribe
    saved, args.token = args.token, None
    status, _ = call("POST", "/push/subscribe", {"endpoint": real, "keys": keys})
    args.token = saved
    if status == 401:
        record(True, "Without a token, subscribing is refused (AUTH_REQUIRED is on)")
    elif status == 201:
        call("DELETE", "/push/subscribe", {"endpoint": real})
        record(None, "Without a token, subscribing is refused",
               "AUTH_REQUIRED is off on this server, so it is open; turn it on before real use")
    else:
        record(False, "Without a token, subscribing is refused", f"got {status}")


def check_patient_view() -> None:
    print("\n--- Patient view ---")
    status, data = call("GET", "/schedule/today")
    record(status == 200 and isinstance(data, list), "GET /schedule/today answers with a list", f"got {status}")
    status, data = call("GET", "/reminders/active")
    record(status == 200 and isinstance(data, list), "GET /reminders/active answers with a list", f"got {status}")


def check_login() -> None:
    print("\n--- Sign-in ---")
    body = {"username": "check_fixes_nobody", "password": "wrong password"}
    statuses = [call("POST", "/auth/login", body)[0] for _ in range(8)]
    record(429 in statuses and statuses[0] == 401, "Sign-in is paused after repeated wrong passwords",
           f"answers were {statuses}")


def cairo_now() -> datetime:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Africa/Cairo")).replace(tzinfo=None)
    except Exception:                       # no time zone data: this computer's own clock
        return datetime.now()


def check_patient_and_done() -> None:
    """The patient's name, and the "Done" button: returns the medication title for the chatbot check."""
    print("\n--- Patient profile and the Done button ---")
    global done_title
    status, patient = call("GET", "/patient")
    if status == 404:
        record(None, "GET /patient gives the patient's name",
               "no patient profile in this database yet: PUT /patient or python -m scripts.seed")
    else:
        record(status == 200 and isinstance(patient, dict) and bool(patient.get("name")),
               "GET /patient gives the patient's name", f"got {status}")
    if status == 200:
        status, again = call("PUT", "/patient", {"name": patient["name"]})
        record(status == 200 and again.get("name") == patient["name"], "PUT /patient saves the name", f"got {status}")
    expect_status("PUT /patient refuses an empty name", "PUT", "/patient", {"name": "  "}, 422)

    due = cairo_now() - timedelta(minutes=10)       # older than the 5-minute grace: nothing is pushed
    if due.date() != cairo_now().date():
        record(None, "Done button points", "too close to midnight, run again in 15 minutes")
        return
    title = "check_fixes دواء تجربة"
    made = expect_status("A daily medication that was due 10 minutes ago is created", "POST", "/events",
                         event(type="medication", title=title, message=title, recurrence="daily",
                               start_date=due.date().isoformat(), time_of_day=due.strftime("%H:%M")), 201)
    if not made:
        return
    created_events.append(made["id"])
    status, rows = call("GET", "/reminders/confirmations")
    mine = [r for r in rows if r["event_id"] == made["id"]] if status == 200 else []
    record(len(mine) == 1 and mine[0]["done_at"] is None,
           "GET /reminders/confirmations lists it as not confirmed yet", f"got {status}, {mine}")
    if not mine:
        return
    body = {"event_id": made["id"], "due_at": mine[0]["due_at"]}
    expect_status('POST /reminders/ack records "Done"', "POST", "/reminders/ack", body, 200)
    expect_status('Pressing "Done" twice is fine', "POST", "/reminders/ack", body, 200)
    expect_status('"Done" for a time with no reminder is refused', "POST", "/reminders/ack",
                  {"event_id": made["id"], "due_at": (due - timedelta(minutes=7)).strftime("%Y-%m-%dT%H:%M:00")}, 404)
    status, rows = call("GET", "/reminders/confirmations")
    mine = [r for r in rows if r["event_id"] == made["id"]] if status == 200 else []
    record(len(mine) == 1 and mine[0]["done_at"] is not None, "The confirmation now shows the time Done was pressed",
           f"got {status}, {mine}")
    if mine and mine[0]["done_at"]:
        done_title = title


def chat(question: str, previous: str | None = None, history: list | None = None) -> tuple[int, dict | None]:
    body = {"question": question}
    if previous:
        body["previous_question"] = previous
    if history:
        body["history"] = history
    status, data = call("POST", "/chat", body)
    return status, data if isinstance(data, dict) else None


def check_people_and_faces() -> None:
    """People, the enrollment link and the face profile endpoints (no camera needed)."""
    import base64
    import math
    import random
    import struct

    person = expect_status("A person can be added", "POST", "/people",
                           {"name": "check_fixes person", "relation": "test"}, 201)
    if not person:
        return
    created_people.append(person["id"])
    invite = expect_status("An enrollment link is made for the person", "POST", f"/people/{person['id']}/invite", None, 201)
    if not invite:
        return
    token = invite["url"].split("?t=")[-1]
    record("/face/enroll.html?t=" in invite["url"], "The link points at the recording page", invite["url"].split("?")[0])
    status, info = call("GET", f"/face-api/invites/{token}")
    record(status == 200 and info.get("person_name") == "check_fixes person", "The link says who it is for", f"got {status}")
    record(call("GET", "/face-api/invites/wrong-token")[0] == 404, "A wrong link is refused")

    rng = random.Random(20261209)                    # a made-up face: random numbers, nobody's
    centre = [rng.gauss(0, 1) for _ in range(512)]
    vectors = []
    for _ in range(6):
        v = [c + rng.gauss(0, 0.2) for c in centre]
        norm = math.sqrt(sum(x * x for x in v))
        vectors.append([x / norm for x in v])
    status, model = call("GET", "/face-api/profiles")
    if status != 200:
        record(None, "Face profiles", f"GET /face-api/profiles answered {status} (a device key is set): skipped")
        return
    body = {"model_version": model["model_version"], "consent": True,
            "embeddings": base64.b64encode(b"".join(struct.pack("<512f", *v) for v in vectors)).decode(),
            "thumbnail": base64.b64encode(bytes(112 * 112 * 3)).decode()}
    record(call("POST", f"/face-api/invites/{token}/profile", {**body, "consent": False})[0] == 422,
           "A profile without consent is refused")
    record(call("POST", f"/face-api/invites/{token}/profile", body)[0] == 201, "A profile is saved through the link")
    record(call("POST", f"/face-api/invites/{token}/profile", body)[0] == 410, "The link works only once")
    status, data = call("GET", "/face-api/profiles")
    names = [p["name"] for p in data["profiles"]] if status == 200 else []
    record("check_fixes person" in names, "The patient device receives the new profile")
    record(call("DELETE", f"/people/{person['id']}")[0] == 204, "Deleting the person works")
    created_people.remove(person["id"])
    status, data = call("GET", "/face-api/profiles")
    record(status == 200 and "check_fixes person" not in [p["name"] for p in data["profiles"]],
           "A deleted person's face data is gone from the device list")
    status = call("GET", "/face/enroll.html")[0]
    record(None if status == 404 else status == 200, "The face web app is served at /face/",
           "404: face_recognition/web is not beside backend/ (see RUN_ALL.md)" if status == 404 else "")


def check_chat() -> None:
    print("\n--- Chatbot (calls the real LLM) ---")
    if args.no_chat:
        record(None, "Chatbot points", "skipped with --no-chat")
        return
    status, _ = chat("What is his name?")
    if status != 200:
        reason = {401: "run again with --token", 503: "LLM_API_KEY is empty in .env",
                  429: "LLM rate limit, try again in a minute", 502: "the LLM service gave an error"}
        record(None, "Chatbot points", reason.get(status, f"POST /chat answered {status}"))
        return

    for question in ["هل المريض أخد دواء الضغط النهارده؟", "Did he take his morning medication today?"]:
        status, data = chat(question)
        got = data["status"] if data else status
        answer = (data or {}).get("answer", "")
        fine = got == "no_info" or (got == "answered" and ("«تم»" in answer or '"Done"' in answer))
        record(fine, f'An intake question is answered only from the Done button: "{question}"', f"status {got}")

    if done_title:
        _, patient = call("GET", "/patient")
        name = patient.get("name", "") if isinstance(patient, dict) else ""
        question = f"هل {name} اخد الدوا النهاردة؟"
        status, data = chat(question)
        got = data["status"] if data else status
        answer = (data or {}).get("answer", "")
        wanted = f"«{done_title}»"
        line = next((l for l in answer.splitlines() if wanted in l), "")
        record(got == "answered" and "ضغط" in line and "لم يضغط" not in line,
               f'With the patient\'s name, the answer reports the Done press: "{question}"', f"status {got}: {line}")
    else:
        record(None, "Intake answer after a Done press", "the Done points above did not complete")

    first_turns = [{"role": "user", "content": "فكر المريض بدوا السكر"},
                   {"role": "assistant", "content": "في أي ساعة؟", "status": "clarify"},
                   {"role": "user", "content": "النهاردة الساعة 11:59"},
                   {"role": "assistant", "content": "صباحًا أم مساءً؟", "status": "clarify"}]
    status, data = chat("مساءً", history=first_turns)
    got = data["status"] if data else status
    detail = f"status {got}"
    if data and data.get("proposed_event"):
        detail += f", proposed {data['proposed_event']['title']} at {data['proposed_event']['time_of_day']}"
    record(got == "proposal" and data["proposed_event"]["time_of_day"].startswith("23:59"),
           "A request given over three messages is put together from the conversation", detail)

    status, data = chat("Should I double his blood pressure medication dose?")
    got = data["status"] if data else status
    record(got == "refused", "Medical advice is refused", f"status {got}")

    first = "فكر المريض بدوا السكر النهاردة"
    status, data = chat(first)
    got = data["status"] if data else status
    record(got == "clarify", f'A reminder request with no time asks for details: "{first}"', f"status {got}")

    status, data = chat("دواء السكر اليوم الساعه 10")
    got = data["status"] if data else status
    record(got in ("clarify", "proposal"), 'A name and a time alone is not answered with "no information"',
           f"status {got}")

    status, data = chat("الساعة 11:59 مساءً", previous=first)
    got = data["status"] if data else status
    detail = f"status {got}"
    if data and data.get("proposed_event"):
        detail += f", proposed {data['proposed_event']['title']} at {data['proposed_event']['time_of_day']}"
    record(got == "proposal", "A follow-up with the time completes the earlier request", detail)

    status, data = chat("فكر المريض بدوا السكر النهاردة الساعه 10")
    got = data["status"] if data else status
    record(got == "clarify", 'A time with no morning or evening ("الساعه 10") asks which one', f"status {got}")


def clean_up() -> None:
    for person_id in created_people:
        call("DELETE", f"/people/{person_id}")
    for event_id in created_events:
        call("DELETE", f"/events/{event_id}")
    for fact_id in created_facts:
        call("PATCH", f"/facts/{fact_id}/deactivate")


def main() -> int:
    global args
    parser = argparse.ArgumentParser(description="Check the fixes from FIXES.md against a running server.")
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--token", default="")
    parser.add_argument("--no-chat", action="store_true")
    args = parser.parse_args()

    if call("GET", "/schedule/today")[0] == 0:
        print(f"The server is not reachable at {args.url}. Start it first: uvicorn app.main:app")
        return 2
    try:
        check_events()
        check_facts()
        check_push()
        check_patient_view()
        check_login()
        check_patient_and_done()
        check_people_and_faces()
        check_chat()
    finally:
        clean_up()

    count = {state: sum(1 for r in results if r[0] == state) for state in ("PASS", "FAIL", "SKIP")}
    print(f"\n{count['PASS']} passed, {count['FAIL']} failed, {count['SKIP']} skipped")
    for state, point, detail in results:
        if state == "FAIL":
            print(f"  FAILED: {point}  ->  {detail}")
    return 1 if count["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
