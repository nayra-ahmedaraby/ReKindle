from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import engine
from app.models import Base
from app.routers import auth, chat, events, facts, patient, push, reminders, schedule
from app.routers.auth import require_caregiver
from app.services.scheduler import scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.AUTH_REQUIRED and not settings.AUTH_SECRET:
        raise RuntimeError("AUTH_REQUIRED is true but AUTH_SECRET is empty in .env")
    Base.metadata.create_all(engine)
    scheduler.start()
    yield
    scheduler.shutdown()


app = FastAPI(title="Rekindle API", lifespan=lifespan)

# Lets the frontend call the API from a different origin (CORS_ORIGINS in .env)
app.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])

# Caregiver only (when AUTH_REQUIRED is true)
for module in (events, facts, chat, patient):
    app.include_router(module.router, dependencies=[Depends(require_caregiver)])

# Patient view and sign-in: always open. GET /schedule?date=, POST /push/subscribe and
# POST /reminders/test guard themselves.
for module in (auth, schedule, push, reminders):
    app.include_router(module.router)

# Small pages for the team, to try things before the real frontend is ready
_BACKEND_DIR = Path(__file__).resolve().parent.parent
if settings.TEST_PAGES:
    app.mount("/push-test", StaticFiles(directory=_BACKEND_DIR / "push_test", html=True), name="push-test")
    app.mount("/chat-test", StaticFiles(directory=_BACKEND_DIR / "chat_test", html=True), name="chat-test")
