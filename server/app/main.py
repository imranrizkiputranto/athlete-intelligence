"""Athlete Intelligence API (repo and package names stay "running-pod" / "runpod").

Run from server/:
    uv run uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload

Pods upload to /upload/... (docs/contracts/upload.md); the dashboard uses /api/...
"""

import asyncio
import hmac
import logging
import re
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import db, streams
from .config import settings
from .routes import evaluation, explain, ingest, runs, upload
from .routes import streams as stream_routes

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    sweeper = asyncio.create_task(streams.run_forever()) if settings.stream_sweep_s > 0 else None
    yield
    if sweeper:
        sweeper.cancel()
    await db.close()


app = FastAPI(title="Athlete Intelligence API", version="0.1.0", lifespan=lifespan)
def has_api_key(request: Request) -> bool:
    given = request.headers.get("x-api-key", "")
    return bool(settings.api_key) and hmac.compare_digest(given.encode(), settings.api_key.encode())


# Public on the hosted dashboard (Imran, 2 Dec): reading, and asking a follow-up question
# (rate-capped in routes/explain.py). Everything else that changes data needs API_KEY.
PUBLIC_WRITES = re.compile(r"^/api/runs/[^/]+/explanations$")


@app.middleware("http")
async def api_key_guard(request: Request, call_next):
    """Hosted server, read-only for visitors: with API_KEY set, every /api request that changes
    something (POST, PUT, PATCH, DELETE) needs it in X-Api-Key, except follow-up questions. Reads
    are public: the hosted dashboard is shown to the examiner without a login (decided 2 Dec, to be
    taken down after marking). Pod uploads (/upload) and streaming ingest (/ingest) keep their own
    per-device keys."""
    path, method = request.url.path, request.method
    if (settings.api_key and path.startswith("/api") and method not in ("GET", "HEAD", "OPTIONS")
            and not (method == "POST" and PUBLIC_WRITES.match(path)) and not has_api_key(request)):
        return JSONResponse({"detail": "API key required to change data"}, status_code=401)
    return await call_next(request)


app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list(), allow_methods=["*"], allow_headers=["*"])
app.include_router(upload.router)
app.include_router(ingest.router)
app.include_router(runs.router, prefix="/api")
app.include_router(explain.router, prefix="/api")
app.include_router(evaluation.router, prefix="/api")
app.include_router(stream_routes.router, prefix="/api")


@app.get("/")
async def health():
    """Same health check as tools/pod_receiver.py: open http://<ip>:8080/ in a browser."""
    await db.get_db().command("ping")
    return {"ok": True, "service": "runpod server", "pipeline_mode": settings.pipeline_mode}
