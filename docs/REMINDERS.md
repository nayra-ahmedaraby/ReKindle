# Reminders part (Member 2)

| File | What it does |
|---|---|
| `app/services/scheduler.py` | The job that runs every 30 seconds and sends due reminders |
| `app/services/push_sender.py` | Sends a Web Push (VAPID) to every browser the patient subscribed from |
| `app/routers/push.py` | `GET /push/vapid-public-key`, `POST /push/subscribe`, `DELETE /push/subscribe` |
| `app/routers/reminders.py` | `GET /reminders/active`, `POST /reminders/test` |
| `frontend/public/sw.js` | The service worker that shows the notification and its "Done" button |
| `tests/test_reminders.py` | 38 tests |

## One-time setup (VAPID keys)

From the `backend` folder:

```bash
vapid --gen
```

```bash
vapid --applicationServerKey
```

The first command creates `private_key.pem` and `public_key.pem`. The second prints
`Application Server Key = B...`. Put that value in `.env` as `VAPID_PUBLIC_KEY`, keep
`VAPID_PRIVATE_KEY=private_key.pem`, and set `VAPID_SUBJECT` to a real `mailto:` address.
Send the keys to the others privately. `*.pem` and `.env` are in `.gitignore`.

## How it works

1. Every 30 seconds the job calls `get_occurrences()` (Member 1) and keeps the occurrences
   with `due_at <= now < due_at + 5 minutes` (the grace window).
2. Each one is pushed and written to `reminder_log` as `sent` or `failed`.
   The unique `(event_id, due_at)` pair means a reminder is never sent twice.
3. A `failed` reminder is tried again on the next runs until the grace window ends
   (for example when the patient view subscribes a minute late).
4. A reminder due at 23:58 is still sent and shown just after midnight.

`GET /reminders/active` does not depend on push. It returns a list, oldest first, of the
occurrences that should be on screen now (`due_at <= now < due_at + REMINDER_DISPLAY_MINUTES`):

```json
[
  {
    "event_id": 3,
    "type": "medication",
    "title": "دواء الضغط",
    "message": "وقت دواء الضغط",
    "due_at": "2026-12-07T20:00:00",
    "expires_at": "2026-12-07T20:05:00"
  }
]
```

The list is empty when nothing is due. If two reminders overlap, the patient view shows the
last item. Nothing in this part records or claims that a medication was taken.

The push payload the service worker receives:

```json
{ "title": "دواء الضغط", "body": "وقت دواء الضغط", "event_id": 3, "type": "medication", "due_at": "2026-12-07T20:00:00" }
```

`DELETE /push/subscribe` takes `{ "endpoint": "https://..." }` and answers 204.
`POST /reminders/test` answers `{ "sent": true, "subscriptions": 1 }`.

## Trying it

1. Run `python -m scripts.seed`, then `uvicorn app.main:app --host 0.0.0.0 --port 8000`.
2. Open `http://localhost:8000/caregiver` on the patient's device (from a phone: the `cloudflared` HTTPS link), tab "الإعدادات".
3. Press "تفعيل الإشعارات", then "إشعار تجريبي".
4. The seed adds an event 2 minutes after it runs: wait for the notification and the full-screen reminder.

## Notes

- Run a single worker (no `--workers`), otherwise the job runs once per worker.
- Times are Cairo time whatever the machine's time zone is (`app/clock.py`). After updating, run `pip install -r requirements.txt` once to get `tzdata`.
- Without VAPID keys the server still runs: pushes are logged as `failed` and
  `/reminders/active` keeps working.
- Sound (FR-12) comes from the device's notification settings; the backend cannot force it.
- Delivery while the app is closed is not guaranteed, and on iPhone Web Push needs the page
  added to the home screen first.
