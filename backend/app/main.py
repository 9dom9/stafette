"""Stafette – FastAPI-Anwendung.

Start (Entwicklung):  python run.py
Die gebaute Oberfläche (frontend/dist) wird von hier mit ausgeliefert –
ein Prozess, ein Port, kein zweiter Server nötig.
"""
from __future__ import annotations

import asyncio
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from . import VERSION, realtime
from .config import settings
from .db import init_db
from .routers import appointments, core, dashboard, files, residents, rx, sis
from .seed import seed_if_empty

mimetypes.add_type("application/manifest+json", ".webmanifest")


@asynccontextmanager
async def lifespan(_: FastAPI):
    realtime.set_loop(asyncio.get_running_loop())
    init_db()
    if settings.demo:
        seed_if_empty()
    yield
    realtime.set_loop(None)


app = FastAPI(
    title="Stafette",
    version=VERSION,
    lifespan=lifespan,
    docs_url="/api/docs" if settings.demo else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if settings.demo else None,
)

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "media-src 'self' blob:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
    "base-uri 'self'; form-action 'self'"
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Permissions-Policy", "microphone=(self), camera=(), geolocation=()")
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    if not path.startswith("/api/docs"):
        response.headers.setdefault("Content-Security-Policy", CSP)
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    """Pydantic-Fehler als ein lesbarer deutscher Satz."""
    parts = []
    for err in exc.errors()[:4]:
        loc = [str(p) for p in err.get("loc", []) if p not in ("body", "query", "path")]
        parts.append((" › ".join(loc) + ": " if loc else "") + str(err.get("msg", "ungültig")))
    return JSONResponse(status_code=422, content={"detail": "Eingabe unvollständig oder ungültig – " + "; ".join(parts)})


@app.get("/api/health")
def health():
    return {"ok": True, "version": VERSION}


for module in (core, dashboard, residents, sis, rx, appointments, files):
    app.include_router(module.router)


@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def api_not_found(rest: str):
    raise HTTPException(404, "Diesen Endpunkt gibt es nicht.")


# ---------------------------------------------------------------- Oberfläche

@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    static = settings.static_dir
    index = static / "index.html"
    if not index.is_file():
        return PlainTextResponse(
            "Stafette-API läuft. Die Oberfläche ist noch nicht gebaut:\n"
            "  cd frontend && npm install && npm run build\n", status_code=200,
        )
    if path:
        candidate = (static / path).resolve()
        try:
            candidate.relative_to(static.resolve())
        except ValueError:
            raise HTTPException(404, "Nicht gefunden.")
        if candidate.is_file():
            headers = {"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else None
            return FileResponse(candidate, headers=headers)
        if Path(path).suffix:
            raise HTTPException(404, "Nicht gefunden.")
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
