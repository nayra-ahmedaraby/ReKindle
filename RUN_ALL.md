# Running Rekindle as one system

One server runs everything: the web app (patient screen and caregiver dashboard), the API,
the relative's recording page and the patient's face recognition view.

## 1. Set up (once)

Backend, from `backend/`:

```bash
python -m venv .venv
```
```bash
.venv\Scripts\activate
```
```bash
pip install -r requirements.txt
```
```bash
python -m scripts.seed
```

(`source .venv/bin/activate` on macOS/Linux.)

Copy your own `.env` **and** `private_key.pem` into `backend/`: neither is in the zip. Without
the `.pem` file the reminders still fill the patient's screen, but no notification is sent.

Web app, from `frontend/` (skip this if the folder `frontend/dist` is already there, as in
the shared zip; needs Node.js):

```bash
npm install
```
```bash
npm run build
```

Run it again after changing anything in `frontend/src`. The server serves `frontend/dist`.

Face recognition, from `backend/` (once, needs the internet; downloads about 120 MB and keeps
14 MB). The models are not in the repository; the InsightFace weights are for non-commercial
research only:

```bash
python -m scripts.get_face_models
```

The shared zip already holds the runtime files (`face_recognition/web/vendor`). From a fresh
clone, make them first (needs Node.js), in `face_recognition/web`: `npm install`, then
`node tools/vendor.mjs` after the models are in place.

Until this is done the face pages say that the files are missing, and the dashboard's people
tab shows a warning.

## 2. Start

From `backend/`:

```bash
uvicorn app.main:app --port 8000
```

Open `http://localhost:8000/`:

| Address | What |
| --- | --- |
| `/` or `/patient` | the patient's screen |
| `/caregiver` | the caregiver's dashboard |
| `/face/` | the patient's face recognition view |
| `/face/multi.html` | the same view for several people at once |
| `/docs` | the API (Swagger) |

If `/` answers that the web app is not built, `frontend/dist` is missing:
build the web app (step 1). If `/face/` answers 404, the folder `face_recognition/web` is
not beside `backend/` (or set `FACE_WEB_DIR` in `.env`).

## 3. Try the whole flow

1. **Caregiver** opens `/caregiver`, tab "الأشخاص والوجوه", adds a person (name + relation)
   and presses the link button. The link is shown once; copy it.
2. **Relative** opens the link on their phone, ticks the consent box and records the
   10-second face video. The page says the recording was saved.
3. **Caregiver** sees the badge turn to "registered".
4. **Patient device** opens `/face/` (the card "مين اللي قدامي؟" on the patient's screen) and
   starts the camera. The registered person is named. A new person appears within a minute,
   without touching the device.
5. **Chatbot** (tab "المساعد الذكي"): the people added in step 1 are known to it.
6. **Reminders**: add one in the tab "الأدوية والمواعيد" a minute or two ahead; it fills the
   patient's screen with the "تم" button, and the dashboard shows who pressed it.
7. **Remember card**: in the tab "الحقائق المعتمدة" switch a fact to "تظهر للمريض". A window
   asks for the wording the patient reads ("بنتك منى..." rather than "بنته منى..."); "اقترح
   صيغة" asks the assistant for one. After saving, it appears on the patient's screen within
   30 seconds.
8. **A line per person**: on a person's card press "أضف جملة يقرأها المريض عند رؤيته". When
   the patient's device recognises that person, the sentence shows under the name (it
   reaches the device within a minute).

On one laptop: do steps 1, 2 and 4 in three browser tabs. The camera works on `localhost`.

### A phone needs HTTPS

Browsers give the camera only to `https://` pages (and `localhost`). To open the link on a
real phone, put the server behind HTTPS and tell it its public address:

```bash
cloudflared tunnel --url http://localhost:8000
```

Then set `PUBLIC_BASE_URL=https://<the address cloudflared printed>` in `backend/.env` and
restart the server, so the links it makes start with that address.

## 4. What is sent where

| | Stays on the phone/device | Goes to the server |
|---|---|---|
| Relative recording | The video and every camera frame (dropped right after processing) | 5 to 8 embeddings (512 numbers each) and one 112×112 picture, once |
| Patient device | Every camera frame; recognition itself | Nothing. It only **downloads** the registered people |

The recording page and the patient view may connect to their own server only
(Content-Security-Policy `connect-src 'self'`), and load no third-party code.

- The link works once, expires after `FACE_INVITE_HOURS` (48), and a new link cancels the old
  one. The server stores only the SHA-256 of the link's token.
- A face that is already registered under another name is refused (it would make both
  people unrecognisable). The other name is not revealed to the person recording.
- Deleting a person in the dashboard deletes their embeddings, picture and links; the
  patient device drops them at its next check (within a minute).
- Embeddings are biometric data. Before real use: `AUTH_REQUIRED=true`, a
  `FACE_DEVICE_KEY`, HTTPS, and a database that is not a file on a laptop.

## 5. Settings (`backend/.env`, all optional)

| Setting | Default | Meaning |
|---|---|---|
| `FACE_WEB_DIR` | `../face_recognition/web` | The face web app folder, served at `/face/` |
| `PUBLIC_BASE_URL` | empty | The address put in enrollment links. Empty = the address the caregiver's browser used |
| `FACE_INVITE_HOURS` | `48` | How long a link stays valid |
| `FACE_DEVICE_KEY` | empty | With a value, the patient device must present it to download profiles. `/people/device-link` gives the address that carries it. Required when `AUTH_REQUIRED=true` |
| `FACE_MODEL_VERSION` | `arcface-w600k_mbf` | Must match `face_recognition/web/js/locked.js` |
| `FACE_MATCH_TAU` | `0.28` | The locked threshold, used for the "already registered" check |

## 6. Tests

| Command | From | Covers |
|---|---|---|
| `pytest` | `backend/` | 359 tests: API, reminders, chatbot logic, people, links, face profiles, the remember card, serving the web app |
| `node --test web/tests/*.mjs` | `face_recognition/` | Matching, enrollment selection, duplicate check, several-people logic |
| `python -m pytest -q tests` | `face_recognition/` | The Python reference pipeline |
| `python -m scripts.smoke_check` | `backend/`, server running | The main behaviours on a live server, one PASS/FAIL line each |

`python web/serve.py` still serves the face app alone (standalone mode: people are added on
the device, and the page calls nothing).

## Notifications do not arrive?

The reminder always fills the patient's screen while the page is open. The notification is
extra, for when the page is closed. In the dashboard, tab "الإعدادات", press "إشعار تجريبي":
it says which of these is the cause.

1. **Key file missing**: `private_key.pem` must be in `backend/` beside `.env`. The server
   prints `Push notifications are off: ...` when it starts.
2. **This device is not subscribed**: press "تفعيل الإشعارات" on the patient's device. Each
   address is separate: a device subscribed at `localhost:5173` is not subscribed at
   `localhost:8000`. A new database also forgets old subscriptions; opening the settings tab
   now registers the device again by itself.
3. **Sent but nothing shows**: on Windows open Settings > System > Notifications, allow the
   browser and turn off "Do not disturb". The browser must be running.
