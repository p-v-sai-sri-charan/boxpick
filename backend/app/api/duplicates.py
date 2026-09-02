from __future__ import annotations

from fastapi import APIRouter, Request

from app.db import repository as repo

router = APIRouter()


@router.get("/duplicates")
def duplicates(request: Request) -> dict:
    """Four tiers: `exact` (identical files, SHA-256), `near` (same image
    re-encoded/resized, pHash), `capture` (same shutter press rendered to
    different files -- RAW/JPEG/HEIC -- via EXIF signature), `similar`
    (burst / same scene, CLIP). Each group marks one photo as the suggested
    keeper; `stats.reclaimable_bytes` is what removing every non-keeper frees.

    `preparing` reports the one-time background backfill of detection signals
    for a library indexed before this feature existed -- results are still
    returned meanwhile, just from the photos hashed so far.
    """
    maint = getattr(request.app.state, "dup_maintenance", None)
    preparing = {"running": False, "total": 0, "done": 0}
    if maint is not None:
        maint.ensure_running()  # idempotent: starts a sweep only if one is pending
        preparing = maint.status()

    conn = repo.connect()
    try:
        result = repo.find_duplicate_groups(conn)
    finally:
        conn.close()

    result["preparing"] = preparing
    return result
