from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.db import repository as repo

router = APIRouter()


@router.delete("/photos/{photo_id}")
def delete_photo(photo_id: int) -> dict:
    """Soft-deletes a single photo row (used by the Duplicates view after the
    Electron main process has already sent the real file to the Recycle Bin
    via shell.trashItem). Never touches the file itself -- that happens on
    the Electron side, this just stops the row from showing up anywhere."""
    conn = repo.connect()
    ok = repo.soft_delete_photo(conn, photo_id)
    conn.commit()
    conn.close()
    if not ok:
        raise HTTPException(404, "photo not found")
    return {"deleted": True}
