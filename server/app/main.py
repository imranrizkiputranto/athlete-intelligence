"""Running Pod API.

Run from server/:
    uv run uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload

Pods upload to /upload/... (docs/contracts/upload.md); the dashboard uses /api/...
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import db
from .config import settings
from .routes import evaluation, explain, runs, upload

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    yield
    await db.close()


app = FastAPI(title="Running Pod API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list(), allow_methods=["*"], allow_headers=["*"])
app.include_router(upload.router)
app.include_router(runs.router, prefix="/api")
app.include_router(explain.router, prefix="/api")
app.include_router(evaluation.router, prefix="/api")


@app.get("/")
async def health():
    """Same health check as tools/pod_receiver.py: open http://<ip>:8080/ in a browser."""
    await db.get_db().command("ping")
    return {"ok": True, "service": "runpod server", "pipeline_mode": settings.pipeline_mode}
