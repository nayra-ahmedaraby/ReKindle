import logging
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import add_missing_columns, engine
from app.models import Base
from app.routers import auth, chat, events, face, facts, patient, people, push, remember, reminders, schedule
from app.routers.auth import require_caregiver
from app.services.push_sender import push_problem
from app.services.scheduler import scheduler


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.AUTH_REQUIRED and not settings.AUTH_SECRET:
        raise RuntimeError("AUTH_REQUIRED is true but AUTH_SECRET is empty in .env")
    Base.metadata.create_all(engine)
    add_missing_columns(engine)
    if problem := push_problem():
        logging.getLogger("uvicorn.error").warning("Push notifications are off: %s", problem)
    scheduler.start()
    yield
    scheduler.shutdown()


app = FastAPI(title="Rekindle API", lifespan=lifespan)

# Lets the frontend call the API from a different origin (CORS_ORIGINS in .env)
app.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])

# Caregiver only (when AUTH_REQUIRED is true)
for module in (events, facts, chat, patient, people):
    app.include_router(module.router, dependencies=[Depends(require_caregiver)])

# Patient view and sign-in: always open. GET /schedule?date=, POST /push/subscribe and
# POST /reminders/test guard themselves. The face endpoints are guarded by the invite
# link's token and by the device key.
for module in (auth, schedule, push, reminders, face, remember):
    app.include_router(module.router)

_BACKEND_DIR = Path(__file__).resolve().parent.parent


# The face recognition web app (patient view at /face/, a relative's recording page at
# /face/enroll.html). Same origin as the API, so its strict Content-Security-Policy holds:
# the page may load code from, and talk to, this server only.
_FACE_CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; "
    "img-src 'self' blob: data:; media-src 'self' blob: mediastream:; worker-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)
_FACE_HEADERS = {
    "Cross-Origin-Opener-Policy": "same-origin",       # with the next one: lets the model use WASM threads
    "Cross-Origin-Embedder-Policy": "require-corp",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Content-Security-Policy": _FACE_CSP,
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",
    "Referrer-Policy": "no-referrer",                  # the invite token in the address is not passed on
    "Cache-Control": "no-store",
}
# Windows may map .js to text/plain in its registry; browsers then refuse to run modules
for _type, _ext in (("text/javascript", ".js"), ("text/javascript", ".mjs"), ("application/wasm", ".wasm")):
    mimetypes.add_type(_type, _ext)


class FaceFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers.update(_FACE_HEADERS)
        return response


_FACE_DIR = Path(settings.FACE_WEB_DIR)
if (_FACE_DIR / "index.html").is_file():
    app.mount("/face", FaceFiles(directory=_FACE_DIR, html=True), name="face")


# The web app (patient screen and caregiver dashboard), so one server runs everything
_APP_PAGES = {"/", "/patient", "/caregiver", "/login"}
_APP_ROOT_FILES = ("icon.svg", "manifest.webmanifest", "sw.js")


def mount_frontend(app: FastAPI, dist) -> bool:
    """Serve the built web app from `dist`. Returns False when it has not been built.

    /patient is both a page of the web app and an API path. A browser opening the page
    asks for HTML and gets the app; the app's own request asks for JSON and gets the API.
    """
    dist = Path(dist)
    index = dist / "index.html"
    if not index.is_file():
        return False

    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="app-assets")

    def _root_file(name: str):
        def serve():
            return FileResponse(dist / name, headers={"Cache-Control": "no-cache"})
        return serve

    for name in _APP_ROOT_FILES:
        if (dist / name).is_file():
            app.add_api_route(f"/{name}", _root_file(name), include_in_schema=False)

    @app.middleware("http")
    async def app_pages(request: Request, call_next):
        wants_page = request.method == "GET" and "text/html" in request.headers.get("accept", "")
        if wants_page and request.url.path in _APP_PAGES:
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return await call_next(request)

    return True


_WEB_APP_BUILT = mount_frontend(app, settings.FRONTEND_DIR)


@app.get("/", include_in_schema=False)
def home():
    """What a non-browser client gets at "/", and what a browser gets before the web app is built."""
    if _WEB_APP_BUILT:
        return {"app": "Rekindle", "web_app": "/patient", "api_docs": "/docs"}
    return {"detail": "The web app is not built yet: run `npm install` and `npm run build` in frontend/ "
                      "(see RUN_ALL.md). The API is documented at /docs."}
