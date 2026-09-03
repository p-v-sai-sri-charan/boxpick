from __future__ import annotations

import os
import platform
import signal
from datetime import datetime, timezone

import onnxruntime as ort
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app import settings as settings_module
from app.config import LOGS_DIR
from app.db import repository as repo
from app.licensing import service as licensing_service

router = APIRouter()


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/system/info")
def system_info(request: Request) -> dict:
    engine = request.app.state.engine
    return {
        "active_provider": engine.active_provider,
        "image_provider": engine.image_provider,
        "text_provider": engine.text_provider,
        "requested_mode": engine.requested_mode,
        "gpu_fallback": engine.gpu_fallback,
        "available_providers": ort.get_available_providers(),
    }


@router.get("/system/settings")
def get_settings() -> dict:
    return settings_module.load_settings()


class ProfileRequest(BaseModel):
    name: str
    email: str
    phone: str | None = None


@router.get("/system/profile")
def get_profile() -> dict:
    return {"profile": settings_module.get_profile()}


@router.post("/system/profile")
def set_profile(body: ProfileRequest) -> dict:
    """Collected once on first launch. Stored in the local config.json, and
    -- once LICENSING_SERVICE_URL is configured -- also pushed (best-effort)
    to the licensing service so the install is counted and reachable for the
    subscription confirmation email. Nothing about the user's photos is ever
    part of this; only name / email / (optional) phone + app version + OS."""
    name = body.name.strip()
    email = body.email.strip()
    phone = (body.phone or "").strip() or None
    if not name:
        raise HTTPException(400, "name is required")
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(400, "enter a valid email address")
    profile = {
        "name": name,
        "email": email,
        "phone": phone,
        "collected_at": datetime.now(timezone.utc).isoformat(),
    }
    settings_module.set_profile(profile)
    licensing_service.sync_install(force=True)
    return {"profile": settings_module.get_profile()}


@router.get("/system/diagnostics")
def diagnostics(request: Request) -> dict:
    engine = request.app.state.engine
    return {
        "active_provider": engine.active_provider,
        "image_provider": engine.image_provider,
        "text_provider": engine.text_provider,
        "requested_mode": engine.requested_mode,
        "gpu_fallback": engine.gpu_fallback,
        "available_providers": ort.get_available_providers(),
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "logs_dir": str(LOGS_DIR),
        "license_status": licensing_service.get_status(),
    }


class UpdateProviderRequest(BaseModel):
    provider_mode: str


@router.post("/system/provider")
def set_provider(body: UpdateProviderRequest, request: Request) -> dict:
    """Persists the CPU/Auto/GPU preference and immediately recreates the
    CLIP ONNX sessions with it -- no app restart needed. Only the CLIP model
    is affected: face detection runs through OpenCV's own DNN backend (a
    separate system from ONNX Runtime execution providers) and OCR
    (RapidOCR) isn't wired to this setting either, both left as CPU-only
    scope decisions for v1 rather than silently pretending to control them."""
    if body.provider_mode not in settings_module.VALID_PROVIDER_MODES:
        raise HTTPException(400, f"provider_mode must be one of {sorted(settings_module.VALID_PROVIDER_MODES)}")
    settings_module.set_provider_mode(body.provider_mode)

    engine = request.app.state.engine
    try:
        engine.load(body.provider_mode)
    except Exception as e:
        raise HTTPException(500, f"failed to load models with provider_mode={body.provider_mode}: {e}")

    return {
        "provider_mode": body.provider_mode,
        "active_provider": engine.active_provider,
        "gpu_fallback": engine.gpu_fallback,
    }


class ResetLibraryRequest(BaseModel):
    keep_folders: bool = True
    keep_collections: bool = True
    reindex: bool = True


@router.post("/system/reset-library")
def reset_library(body: ResetLibraryRequest, request: Request) -> dict:
    """Wipe the index and (by default) re-scan the same folders so everything
    is re-processed with the current pipeline. Original files are untouched.
    Rejected while an index run is active -- pause it or restart the app
    first."""
    manager = request.app.state.indexing_manager
    if manager.running and not manager.paused:
        raise HTTPException(409, "indexing is running -- pause it or wait, then reset")

    conn = repo.connect()
    try:
        result = repo.reset_library(
            conn,
            keep_folders=body.keep_folders,
            keep_collections=body.keep_collections,
        )
    finally:
        conn.close()

    for m in ("dup_maintenance", "reclassify_maintenance"):
        obj = getattr(request.app.state, m, None)
        if obj is not None:
            obj.stop()

    started = False
    if body.reindex and result["folders"]:
        started = manager.start(result["folders"])

    return {**result, "reindexing": started}


@router.post("/shutdown")
def shutdown() -> dict:
    # Signals uvicorn's own process to begin a graceful shutdown -- the
    # mechanism the plan's Electron main process falls back from before
    # resorting to a hard process-tree kill.
    os.kill(os.getpid(), signal.SIGTERM)
    return {"status": "shutting down"}
