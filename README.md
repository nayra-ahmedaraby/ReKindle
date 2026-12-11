# Rekindle

An assistive system for people living with Alzheimer's disease and the family members who care
for them. It simulates a pair of smart glasses in the browser: it tells the patient **who is in
front of them**, **reminds** them of medication and appointments, and gives the caregiver a
dashboard with a **chatbot** that answers only from the stored records.

DEPI graduation project, Microsoft Machine Learning track. Supervised by Sherif Salem.

## What it does

| Feature | For | How it works |
|---|---|---|
| Face recognition | Patient | Runs entirely on the patient's device. Names a registered person and their relation; says "not sure" for anyone else. A second page handles several people at once |
| Enrollment by link | Relatives | The caregiver sends a one-time link. The relative records a 10-second video on their own phone; only 5 to 8 embeddings and one small picture are uploaded, never the video |
| Reminders | Patient | Medication, appointments and activities, once or repeating. A due reminder fills the screen and is sent as a notification; the patient confirms with "Done" |
| Remember card | Patient | Facts the caregiver chose, written in words addressed to the patient |
| Dashboard and chatbot | Caregiver | Schedule, people, facts, and who confirmed which reminder. The chatbot answers from the records, proposes new reminders for confirmation, and refuses medical advice |

## How it is built

```
Browser (patient screen, caregiver dashboard)      Browser (face pages)
   React + TypeScript + Tailwind                      MediaPipe BlazeFace + MobileFaceNet (ONNX Runtime Web)
                 \                                       /
                  FastAPI server (one process serves everything)
                  SQLAlchemy + SQLite · APScheduler · Web Push · LLM (OpenAI-compatible API)
```

| Folder | Contents |
|---|---|
| `backend/` | The API, the reminder scheduler, the chatbot, and 359 automated tests |
| `frontend/` | The web app: patient screen and caregiver dashboard (Arabic, right to left) |
| `face_recognition/` | The model evaluation in Python (`rekindle_face/`, `run_*.py`) and the browser app (`web/`) |
| `docs/` | The project documentation (PDF) and the team's design notes |

## Run it

Full steps, including phones and notifications: **[RUN_ALL.md](RUN_ALL.md)**. In short:

```bash
cd backend
python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                 # Windows: copy .env.example .env
python -m scripts.seed
python -m scripts.get_face_models
uvicorn app.main:app --port 8000
```

Build the web app once (`npm install`, then `npm run build`, in `frontend/`) and the face
runtime files once (`npm install`, then `node tools/vendor.mjs`, in `face_recognition/web/`).
Then open `http://localhost:8000/`.

The chatbot needs an API key in `backend/.env` (`LLM_API_KEY`); everything else works without one.
Secrets (`.env`, `*.pem`), the database and the model weights are never committed.

## Results

Face recognition, measured on public data (details and method in
[face_recognition/README.md](face_recognition/README.md) and
[face_recognition/ML_WORKFLOW.md](face_recognition/ML_WORKFLOW.md)):

| Measure | Result |
|---|---|
| Registered people named correctly | 99.34% |
| Strangers given someone's name | 0.47% |
| LFW verification accuracy | 99.25% ± 0.30 |
| Time per frame on a laptop | about 60 ms |

Chatbot: 30 of 30 questions of the team's question set answered correctly, typical reply 0.8 s.

## Tests

| Command | From | Covers |
|---|---|---|
| `pytest` | `backend/` | 359 tests: API, reminders, chatbot logic, people, enrollment links, face profiles |
| `node --test web/tests/*.mjs` | `face_recognition/` | The browser's decision logic against the Python reference |
| `python -m pytest -q tests` | `face_recognition/` | The Python pipeline |

## Limits and future work

- Not yet tested with real patients or on real glasses; the face results come from public datasets.
- The face detector is a short-range model: a face far from the camera is not found.
- The InsightFace weights are licensed for non-commercial research only.
- The first plan used Azure services. This version runs on one local server; cloud deployment,
  a voice assistant and real glasses hardware are future work (see the project documentation).

## Team

Nayra Ahmed · Nada Kotkat · Mariam Mohamed · Michael Samaan · Naheel Mohamed · Mahmoud Elsoly

## More

- [Project documentation](docs/Rekindle_Project_Documentation.pdf)
- [Backend design guide](docs/BACKEND_GUIDE.md) · [Calendar](docs/CALENDAR.md) · [Reminders](docs/REMINDERS.md)
- [Frontend](frontend/README.md) · [Face web app](face_recognition/web/README.md)
