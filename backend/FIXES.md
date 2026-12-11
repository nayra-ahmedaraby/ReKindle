# Fixes of December 8, 2026

What changed after the code review. Tests: `pytest` from `backend` (302 tests; the new ones are in `tests/test_fixes.py` and `tests/test_conversation.py`).

## Reminders

| Problem | Fix |
|---|---|
| No push was sent when the seed had never run (no row in `patients`) | The reminder job always includes `PATIENT_ID` from `.env` |
| A device whose push failed was never retried once another device got the reminder | The reminder stays `partial` in `reminder_log` and only the missing devices are retried until the 5 minute grace window ends |
| On the night the clock goes forward, a reminder between 00:00 and 00:59 never came | It comes one hour later (00:30 becomes 01:30) |
| On the night the clock goes back, reminders between 23:00 and 23:59 showed twice | They show once |

## Push subscriptions (changes for the frontend)

- `POST /push/subscribe` only accepts `https://` addresses of the browser push services (Chrome, Firefox, Edge, Safari). The list is `PUSH_ALLOWED_HOSTS` in `.env`. Anything else answers 422.
- When `AUTH_REQUIRED=true`, `POST /push/subscribe` and `POST /reminders/test` need the caregiver's token. The caregiver signs in once on the patient's device to turn notifications on. `GET /push/vapid-public-key`, `DELETE /push/subscribe`, `/schedule/today` and `/reminders/active` stay open. While `AUTH_REQUIRED=false` nothing changes.

## Events and facts (changes for the frontend)

- `POST /events` answers 422 for an event that is already over (a one-time event in the past, or a repeating one whose `end_date` has passed). Editing an old event with `PUT` still works.
- A weekly event whose `days_of_week` never fall between `start_date` and `end_date` answers 422.
- A fact can be at most `FACT_MAX_CHARS` characters (500), and there can be at most `MAX_ACTIVE_FACTS` active facts (100, then 409).

## Chatbot

- An empty reply from the model, or Groq's "invalid JSON" error, gives the fixed "no information" answer instead of a 500 or 502.
- A question about whether a medication was taken, skipped or missed is never answered in the model's words. The answer is written by code from the "Done" confirmations (see below).

- After a `clarify` answer the caregiver can send only the missing details. The frontend sends the earlier message back as `previous_question` in `POST /chat` (optional field), and the two are read as one request. `chat_test/index.html` shows how.
- A message that only gives a name and a time ("دواء السكر اليوم الساعه 10") is never answered with "no information"; it gets `clarify` or a proposal.
- The `clarify` text now asks for morning or evening and its example is a complete request.

## Conversation, patient name and the "Done" button (new features)

These three were asked for after the fixes. The third one changes a rule in the project documents, see the note at the end.

**The chatbot reads the conversation.** `POST /chat` takes an optional `history`: the earlier turns, oldest first, each `{"role": "user" | "assistant", "content": "...", "status": "<the status of that answer>"}`. The server keeps no memory, so the frontend sends it with every question (the last 8 turns are used). A request can now be given over several messages (name, then the hour, then "مساءً"), and follow-ups such as "وبكرة؟" are understood. `previous_question` still works. `chat_test/index.html` shows how.

**An hour is never guessed.** When the caregiver gives an hour with no morning or evening, the reply is `clarify` with "هل تقصد الساعة 10 صباحًا أم مساءً؟", checked in code. Before, the model could pick the morning and the reply was "this time has already passed".

**The patient's name.** `GET /patient` and `PUT /patient {"name": "محمد"}` (caregiver token when `AUTH_REQUIRED=true`). The chatbot is told that the name, in Arabic or English spelling, means the patient: "فكر محمد بالدوا النهاردة الساعة 9 مساءً" is a normal reminder request.

**"Done" on a reminder.**

- `POST /reminders/ack {"event_id": 3, "due_at": "2026-12-08T20:00:00"}`: the patient pressed "Done". Both values come from `/reminders/active` or from the push payload. Open like the rest of the patient view. Pressing twice keeps the first time. Refused when there is no such reminder (404), when it is not due yet or is older than 24 hours (422).
- A confirmed reminder leaves `/reminders/active` at once.
- `GET /reminders/confirmations?day=YYYY-MM-DD` (caregiver): the day's due reminders with `done_at` or `null`.
- New table `reminder_acks`, created automatically when the server starts.
- `push_test/sw.js` shows the notification button, and `push_test/index.html` the button on the full-screen reminder.
- "هل محمد اخد الدوا النهاردة؟" is answered by code, one line per medication that was due: "«دواء السكر» (20:00): ضغط محمد «تم» الساعة 20:03." or "لم يضغط محمد «تم» حتى الآن.", then a note that "Done" is the patient's own tap and not proof. "امبارح" / "yesterday" gives yesterday. With no medication due yet the answer is still "no information".

**Note for the project documents.** They say the system "never records or claims that a medication was taken" and that the patient view is display only. With this feature the system records that the patient pressed "Done" and reports exactly that. It still never says the medication was taken. The documents should be updated to match, or the feature left out of the demo.

## People and face enrollment by link (new, December 9)

The backend and the face recognition app now run as one system; steps in `RUN_ALL.md`.

- `GET/POST /people`, `DELETE /people/{id}`, `DELETE /people/{id}/face`: the caregiver's list (the `familiar_people` table, which the chatbot already reads). Each person shows `face_registered` and `invite_pending`.
- `POST /people/{id}/invite` returns `{url, expires_at}`: a link the caregiver sends to the relative. One use, 48 hours, a new link cancels the old one, only the token's hash is stored.
- The relative opens the link (`/face/enroll.html?t=…`) and records on their own phone. `POST /face-api/invites/{token}/profile` receives 5 to 8 embeddings and one 112×112 picture. No video or frame is sent.
- `GET /face-api/profiles` is what the patient device downloads (`X-Device-Key` when `FACE_DEVICE_KEY` is set). Recognition still runs on the device.
- The face web app is served at `/face/` with the same strict headers as its own `serve.py`.
- **Documents to update:** "all face data stays on the device" is no longer exact. Correct wording: *the video and the camera frames never leave the device; the embeddings and one picture of each consenting person are stored on the Rekindle server so the caregiver can manage them.*

## Slow answers

Groq sometimes holds a call for 20 seconds or more. With a backup model set, the main model now gets `LLM_SWITCH_SECONDS` (8) before the backup is asked, and the backup gets `LLM_TIMEOUT_SECONDS` (15) with no retry. Without a backup the main model gets `LLM_TIMEOUT_SECONDS`.

## Checking the fixes on a running server

`python -m scripts.check_fixes` (server running in another terminal) prints PASS, FAIL or SKIP for each point above. Add `--token <access_token>` when `AUTH_REQUIRED=true`, or `--no-chat` to skip the points that call the real LLM.

## Sign-in

- After `LOGIN_MAX_FAILURES` wrong passwords (5) sign-in is paused for `LOGIN_LOCK_MINUTES` (5) and answers 429.
- Changing the caregiver's password ends the tokens made with the old one.
- A token lasts the same number of real hours on the nights the clock changes.

## Settings

- `.env`, `rekindle.db` and `private_key.pem` are found in the `backend` folder whatever folder the server is started from.
- `DATABASE_URL` works with databases other than SQLite.
- `TEST_PAGES=false` turns off `/push-test/` and `/chat-test/`.
- `requirements.txt` has fixed versions.

## Facts on the patient's screen ("remember" card)

- A fact has a new switch, `show_to_patient` (off by default). `POST /facts` and `PUT /facts/{id}` accept it; leaving it out of a `PUT` keeps the current setting.
- `GET /remember` (open, like the rest of the patient view) returns the id and text of the active facts with the switch on, and nothing else. The patient screen shows them one at a time.
- Every active fact still feeds the chatbot, whatever the switch says.
- A database made before this change gets the new column when the server starts; existing facts stay hidden from the patient.

## One server for the web app too

- The server serves the built web app (`frontend/dist`) when it exists: `/`, `/patient`, `/caregiver`, `/login`. The page of links for the team moved to `/team` (it stays at `/` while the web app is not built).
- `FRONTEND_DIR` in `.env` changes the folder.

## Still to do by hand

- The Groq key in `.env` and `private_key.pem` were shared inside a zip file. Create a new Groq key, run `vapid --gen` again, and resubscribe the patient's device.
