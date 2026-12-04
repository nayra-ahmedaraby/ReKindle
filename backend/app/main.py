from contextlib import asynccontextmanager
from importlib import import_module

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import engine
from app.models import Base

ROUTER_NAMES = ("events", "schedule", "push", "reminders", "facts", "chat")


def _load(module_path: str):
    """Import a module, or return None if that module itself does not exist yet.

    Until Members 2 and 3 merge their files, their routers and the scheduler are
    simply skipped. Once everything is merged this can be replaced by the plain
    imports from the README. A real error inside an existing module still raises.
    """
    try:
        return import_module(module_path)
    except ModuleNotFoundError as ex:
        if ex.name == module_path:
            return None
        raise


scheduler_module = _load("app.services.scheduler")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    if scheduler_module:
        scheduler_module.scheduler.start()
    yield
    if scheduler_module:
        scheduler_module.scheduler.shutdown()


app = FastAPI(title="Rekindle API", lifespan=lifespan)

# Lets the frontend call the API from a different origin
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for name in ROUTER_NAMES:
    module = _load(f"app.routers.{name}")
    if module:
        app.include_router(module.router)
