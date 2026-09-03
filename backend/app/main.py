from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler

from fastapi import FastAPI
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.api import collections, duplicates, jobs, licensing, people, photos, search, system
from app.config import LOGS_DIR, ensure_app_dirs
from app.indexing.dup_maintenance import DuplicateMaintenance
from app.indexing.manager import IndexingManager
from app.indexing.reclassify import ReclassifyMaintenance
from app.licensing import service as licensing_service
from app.ml.clip_model import ClipEngine
from app.ml.doc_classifier import DocClassifier
from app.ml.face_model import FaceEngine
from app.ml.mood_model import MoodClassifier
from app.ml.ocr_model import OcrEngine
from app.settings import get_provider_mode

ensure_app_dirs()
_log_handlers = [logging.StreamHandler()]
try:
    _log_handlers.append(
        RotatingFileHandler(LOGS_DIR / "backend.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    )
except OSError:
    pass  # diagnostics is a convenience, not worth failing startup over
logging.basicConfig(
    level=logging.INFO,
    handlers=_log_handlers,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    force=True,
)


class TokenAuthMiddleware(BaseHTTPMiddleware):
    """Rejects requests unless they carry `Authorization: Bearer <AUTH_TOKEN>`.
    A no-op if AUTH_TOKEN isn't set (dev-mode convenience per M2 -- Electron
    always sets it once M3 wires up the sidecar spawn)."""

    async def dispatch(self, request: Request, call_next):
        token = os.environ.get("AUTH_TOKEN")
        if token and request.headers.get("authorization") != f"Bearer {token}":
            return JSONResponse({"detail": "unauthorized"}, status_code=401)
        return await call_next(request)


def create_app() -> FastAPI:
    app = FastAPI(title="BoxPick Sidecar")
    app.add_middleware(TokenAuthMiddleware)

    ensure_app_dirs()

    engine = ClipEngine()
    engine.load(get_provider_mode())
    app.state.engine = engine

    face_engine = FaceEngine()
    face_engine.load()
    app.state.face_engine = face_engine

    ocr_engine = OcrEngine()
    ocr_engine.load()
    app.state.ocr_engine = ocr_engine

    mood_classifier = MoodClassifier(engine)
    mood_classifier.load()
    app.state.mood_classifier = mood_classifier

    doc_classifier = DocClassifier(engine)
    doc_classifier.load()
    app.state.doc_classifier = doc_classifier

    app.state.indexing_manager = IndexingManager(engine, face_engine, ocr_engine, mood_classifier, doc_classifier)

    # Backfill duplicate-detection signals (file_hash / phash / capture_sig)
    # for any library indexed before those columns existed -- on a background
    # thread so it never blocks a request. No-op once caught up.
    app.state.dup_maintenance = DuplicateMaintenance()
    try:
        app.state.dup_maintenance.ensure_running()
    except Exception as e:
        logging.getLogger(__name__).warning(f"dup-maintenance start failed: {e}")

    # Re-derive is_document / doc_type / mood for photos indexed before the
    # CLIP document gate (embedding-only, cheap). No-op once caught up.
    app.state.reclassify_maintenance = ReclassifyMaintenance(doc_classifier, mood_classifier)
    try:
        app.state.reclassify_maintenance.ensure_running()
    except Exception as e:
        logging.getLogger(__name__).warning(f"reclassify start failed: {e}")

    try:
        licensing_service.sync_on_startup()
    except Exception as e:
        # Never let a licensing hiccup take the whole app down with it --
        # get_status()'s offline grace period is exactly what carries the
        # app forward on stale/absent state.
        logging.getLogger(__name__).warning(f"licensing sync failed at startup: {e}")

    app.include_router(system.router)
    app.include_router(jobs.router)
    app.include_router(search.router)
    app.include_router(people.router)
    app.include_router(collections.router)
    app.include_router(duplicates.router)
    app.include_router(photos.router)
    app.include_router(licensing.router)
    return app


app = create_app()
