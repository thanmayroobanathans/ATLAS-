from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api import core, discover, intel, outreach, product, scoring, sources
from .discovery import runner  # noqa: F401  (registers the 'discover' task)
from .api.deps import limiter
from .config import settings
from .migrate import run_migrations
from .tasks import Worker

logging.basicConfig(level=logging.INFO)
_FE = Path(__file__).resolve().parent.parent / "frontend"
FRONTEND = _FE / "dist" if (_FE / "dist" / "index.html").exists() else _FE   # the built browser app, when present


@asynccontextmanager
async def lifespan(app: FastAPI):
    run_migrations()
    worker = Worker()
    if settings.run_scheduler:
        worker.start()  # recovers stale tasks first
    yield
    worker.stop()


app = FastAPI(title="ATLAS", version=__version__, lifespan=lifespan)


@app.middleware("http")
async def global_rate_limit(request: Request, call_next):
    ip = request.client.host if request.client else "?"
    if request.url.path.startswith("/api") and not limiter.check((ip, "api"), settings.api_rate_per_minute):
        return JSONResponse({"detail": "Too many requests"}, status_code=429)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    return resp


@app.get("/api/health")
def health():
    return {"status": "ok", "version": __version__}


app.include_router(core.router, prefix="/api")
app.include_router(discover.router, prefix="/api")
app.include_router(intel.router, prefix="/api")
app.include_router(scoring.router, prefix="/api")
app.include_router(sources.router, prefix="/api")
app.include_router(product.router, prefix="/api")
app.include_router(outreach.router, prefix="/api")


@app.get("/oauth-return", include_in_schema=False)
def oauth_return():
    """Landing page for Google's redirect. It deliberately does not read or echo the code: copy the address bar into ATLAS."""
    from fastapi.responses import HTMLResponse
    return HTMLResponse("<!doctype html><meta charset=utf-8><title>ATLAS: Gmail authorisation</title><body style='font:16px system-ui;max-width:36em;margin:3em auto;padding:0 1em'>"
                        "<h1>Almost done</h1><p>Copy the full address from this page's address bar, return to ATLAS (Outreach, Safety and Gmail) and paste it into the box.</p>"
                        "<p>You can close this tab afterwards.</p>")

if FRONTEND.exists():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
