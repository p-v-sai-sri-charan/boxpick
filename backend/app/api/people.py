from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import repository as repo

router = APIRouter()


def _unlink_quietly(*paths: str | None) -> None:
    for p in paths:
        if p:
            try:
                os.remove(p)
            except OSError:
                pass


@router.get("/people")
def list_people() -> dict:
    conn = repo.connect()
    result = repo.list_people(conn)
    conn.close()
    return {"people": result}


@router.get("/people/{person_id}/photos")
def person_photos(person_id: int) -> dict:
    conn = repo.connect()
    result = repo.person_photos(conn, person_id)
    conn.close()
    return {"results": result}


class RenamePersonRequest(BaseModel):
    name: str | None = None


@router.post("/people/{person_id}/name")
def rename_person(person_id: int, body: RenamePersonRequest) -> dict:
    conn = repo.connect()
    row = conn.execute("SELECT id FROM people WHERE id = ?", (person_id,)).fetchone()
    if row is None:
        conn.close()
        raise HTTPException(404, "person not found")
    name = body.name.strip() if body.name else None
    repo.rename_person(conn, person_id, name or None)
    conn.commit()
    conn.close()
    return {"id": person_id, "name": name}


@router.delete("/people/{person_id}")
def delete_person(person_id: int) -> dict:
    """Drop a whole cluster (e.g. a false detection, or an unwanted grouping).
    The photos are untouched -- only the face detections and the person go."""
    conn = repo.connect()
    try:
        thumb = repo.delete_person(conn, person_id)
        if thumb is None:
            raise HTTPException(404, "person not found")
        conn.commit()
    finally:
        conn.close()
    _unlink_quietly(thumb)
    return {"deleted": person_id}


class MergePeopleRequest(BaseModel):
    target_id: int
    source_ids: list[int]


@router.post("/people/merge")
def merge_people(body: MergePeopleRequest) -> dict:
    """Fold source clusters into the target. Future indexing matches against
    the target's rebuilt (combined) representative embedding."""
    conn = repo.connect()
    try:
        result = repo.merge_people(conn, body.target_id, body.source_ids)
        conn.commit()
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()
    _unlink_quietly(*result.pop("removed_thumbnails", []))
    return result
