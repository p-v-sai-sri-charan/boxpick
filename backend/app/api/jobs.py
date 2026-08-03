from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from app.db import repository as repo
from app.licensing.service import require_active

router = APIRouter()


class IndexStartRequest(BaseModel):
    folders: list[str]


@router.post("/index/start", dependencies=[Depends(require_active)])
def start_index(body: IndexStartRequest, request: Request) -> dict:
    if not body.folders:
        raise HTTPException(400, "folders must be non-empty")

    manager = request.app.state.indexing_manager
    started = manager.start(body.folders)

    conn = repo.connect()
    status = repo.job_status(conn)
    conn.close()
    return {"started": started, "running": manager.running, "paused": manager.paused, **status}


@router.get("/jobs/status")
def jobs_status(request: Request) -> dict:
    manager = request.app.state.indexing_manager
    conn = repo.connect()
    status = repo.job_status(conn)
    conn.close()
    return {"running": manager.running, "paused": manager.paused, **status}


@router.post("/jobs/pause")
def pause_index(request: Request) -> dict:
    request.app.state.indexing_manager.pause()
    return {"paused": True}


@router.post("/jobs/resume")
def resume_index(request: Request) -> dict:
    request.app.state.indexing_manager.resume()
    return {"paused": False}


@router.get("/folders")
def list_folders() -> dict:
    conn = repo.connect()
    result = repo.list_scan_folders(conn)
    conn.close()
    return {"folders": result}


@router.delete("/folders/{folder_id}")
def remove_folder(folder_id: int) -> dict:
    """Stops watching the folder and soft-deletes every photo under it (same
    as a file disappearing from disk) -- never touches the actual files.
    Reversible: adding the same folder back via /index/start revives them."""
    conn = repo.connect()
    path = repo.remove_scan_folder(conn, folder_id)
    if path is None:
        conn.close()
        raise HTTPException(404, "folder not found")
    conn.commit()
    conn.close()
    return {"removed": True, "path": path}
