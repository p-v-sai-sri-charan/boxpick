from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import repository as repo

router = APIRouter()


class CreateCollectionRequest(BaseModel):
    kind: str
    name: str


@router.get("/collections")
def list_collections(kind: str) -> dict:
    if kind not in repo.VALID_COLLECTION_KINDS:
        raise HTTPException(400, f"kind must be one of {sorted(repo.VALID_COLLECTION_KINDS)}")
    conn = repo.connect()
    result = repo.list_collections(conn, kind)
    conn.close()
    return {"collections": result}


@router.post("/collections")
def create_collection(body: CreateCollectionRequest) -> dict:
    if body.kind not in repo.VALID_COLLECTION_KINDS:
        raise HTTPException(400, f"kind must be one of {sorted(repo.VALID_COLLECTION_KINDS)}")
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "name must be non-empty")
    conn = repo.connect()
    result = repo.create_collection(conn, body.kind, name)
    conn.commit()
    conn.close()
    return result


@router.delete("/collections/{collection_id}")
def delete_collection(collection_id: int) -> dict:
    conn = repo.connect()
    if repo.get_collection(conn, collection_id) is None:
        conn.close()
        raise HTTPException(404, "collection not found")
    repo.delete_collection(conn, collection_id)
    conn.commit()
    conn.close()
    return {"deleted": True}


@router.get("/collections/{collection_id}/photos")
def get_collection_photos(collection_id: int) -> dict:
    conn = repo.connect()
    collection = repo.get_collection(conn, collection_id)
    if collection is None:
        conn.close()
        raise HTTPException(404, "collection not found")
    results = repo.collection_photos(conn, collection_id)
    conn.close()
    return {"collection": collection, "results": results}


class PhotoIdsRequest(BaseModel):
    photo_ids: list[int]


@router.post("/collections/{collection_id}/photos")
def add_photos(collection_id: int, body: PhotoIdsRequest) -> dict:
    conn = repo.connect()
    if repo.get_collection(conn, collection_id) is None:
        conn.close()
        raise HTTPException(404, "collection not found")
    repo.add_photos_to_collection(conn, collection_id, body.photo_ids)
    conn.commit()
    conn.close()
    return {"added": len(body.photo_ids)}


@router.post("/collections/{collection_id}/photos/remove")
def remove_photos(collection_id: int, body: PhotoIdsRequest) -> dict:
    conn = repo.connect()
    if repo.get_collection(conn, collection_id) is None:
        conn.close()
        raise HTTPException(404, "collection not found")
    repo.remove_photos_from_collection(conn, collection_id, body.photo_ids)
    conn.commit()
    conn.close()
    return {"removed": len(body.photo_ids)}
