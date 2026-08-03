from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import repository as repo

router = APIRouter()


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
