from __future__ import annotations

from fastapi import APIRouter

from app.db import repository as repo

router = APIRouter()


@router.get("/duplicates")
def duplicates() -> dict:
    conn = repo.connect()
    groups = repo.find_duplicate_groups(conn)
    conn.close()
    return {"groups": groups}
