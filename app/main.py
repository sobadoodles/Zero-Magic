"""Run exactly one worker: python -m uvicorn app.main:app --reload"""
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from contextlib import asynccontextmanager

from app.auth import COOKIE, router as auth_router
from app.team import router as team_router
from app.cards import router as cards_router
from app.assistant import router as assistant_router
from app.prds import router as prds_router
from app.documents import router as documents_router
from app.knowledge import router as knowledge_router
from app.boards import router as boards_router
from app.projects import router as projects_router
from app.stats import router as stats_router
from app.team_boards import migrate_stamp_records, router as team_boards_router
from app.teams import router as teams_router
from app.member_profiles import router as member_profiles_router
from app.users import router as users_router
from app.notifications import router as notifications_router
from app.runner_api import router as runner_router
from app.observability import configure_logging

configure_logging()


@asynccontextmanager
async def lifespan(application):
    # P2 migration (docs/specs/boards.md): idempotent — creates the default
    # board for pre-tenancy databases and stamps board_id onto records that
    # lack one. Runs before the first request, after tables exist.
    migrate_stamp_records()
    yield


app = FastAPI(title="Zero Magic API", lifespan=lifespan)


@app.exception_handler(UnicodeEncodeError)
async def reject_unencodable_text(request: Request, exc: UnicodeEncodeError):
    """A lone UTF-16 surrogate survives JSON decoding but not UTF-8 encoding.

    Schema validators catch the documented text fields; this is the backstop so
    any other path (a payload field we did not anticipate) still answers 422
    instead of leaking a 500 from the storage encoder (OWASP A10).
    """
    return JSONResponse({"detail": "Text contains an unsupported character."}, status_code=422)

app.add_middleware(TrustedHostMiddleware, allowed_hosts=[
    host.strip() for host in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if host.strip()
])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        # CSRF guards (Origin / Sec-Fetch-Site) protect *ambient* credentials —
        # i.e. the session cookie, which a browser attaches automatically. A
        # `Authorization: Bearer` header is explicit: no cross-site attacker
        # can produce it from a browser without the secret already being
        # stolen, and CORS without an Allow-Credentials preflight blocks it.
        # So a Bearer-only mutation skips the origin checks but still requires
        # JSON. "Bearer-only" means *no session cookie rides along*: the skip
        # is for the credential path, not the header. Presence of the header
        # is not proof the token validates, and require_user resolves the
        # cookie first — so cookie + any Bearer must stay under the guards.
        has_bearer = request.headers.get("authorization", "").startswith("Bearer ")
        has_cookie = bool(request.cookies.get(COOKIE, ""))
        if not (has_bearer and not has_cookie):
            origin = request.headers.get("origin")
            if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
                return JSONResponse({"detail":"Cross-origin changes are not allowed."}, status_code=403)
            if request.headers.get("sec-fetch-site") == "cross-site":
                return JSONResponse({"detail":"Cross-site changes are not allowed."}, status_code=403)
        if request.method != "DELETE" and request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            return JSONResponse({"detail":"Send changes as application/json."}, status_code=415)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(auth_router)
app.include_router(team_router)
app.include_router(cards_router)
app.include_router(assistant_router)
app.include_router(prds_router)
app.include_router(documents_router)
app.include_router(knowledge_router)
app.include_router(boards_router)
app.include_router(projects_router)
app.include_router(stats_router)
app.include_router(team_boards_router)
app.include_router(teams_router)
app.include_router(member_profiles_router)
app.include_router(users_router)
app.include_router(notifications_router)
app.include_router(runner_router)
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/", include_in_schema=False)
def homepage():
    return FileResponse(FRONTEND_DIR / "index.html", headers={"Cache-Control":"no-store"})


@app.get("/health")
def health_check():
    return {"status":"ok"}
