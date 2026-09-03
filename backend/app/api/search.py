from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.db import repository as repo
from app.licensing.service import require_active

router = APIRouter()


class SearchRequest(BaseModel):
    query: str
    limit: int = 20
    date_from: str | None = None  # ISO date/datetime, inclusive
    date_to: str | None = None    # ISO date/datetime, exclusive (whole day if date-only)
    place: str | None = None      # exact match against a value from GET /places


@router.post("/search", dependencies=[Depends(require_active)])
def search(body: SearchRequest, request: Request) -> dict:
    conn = repo.connect()
    query = body.query.strip()
    date_kwargs = dict(date_from=body.date_from, date_to=body.date_to, place=body.place)

    # A query matching a known person/place/mood name is almost certainly a
    # request for "photos of/at/feeling X", not a general semantic-content
    # query -- each takes priority over CLIP search rather than blending
    # with it, checked in this order since it's the most likely intent.
    if query:
        person = repo.find_person_by_name(conn, query)
        if person is not None:
            results = repo.person_photos(conn, person["id"], **date_kwargs)[: body.limit]
            conn.close()
            return {"query": body.query, "matched_person": person["name"], "results": results}

        place_match = repo.find_place_by_query(conn, query)
        if place_match is not None:
            results = repo.place_photos(conn, place_match, **date_kwargs)[: body.limit]
            conn.close()
            return {"query": body.query, "matched_place": place_match, "results": results}

        mood_match = repo.find_mood_by_query(conn, query)
        if mood_match is not None:
            results = repo.mood_photos(conn, mood_match, **date_kwargs)[: body.limit]
            conn.close()
            return {"query": body.query, "matched_mood": mood_match, "results": results}

    # General case: blend semantic (CLIP) results with OCR document-text
    # matches. Document matches are a stronger, more literal signal (the
    # user typed words that are literally in the photo) so they're placed
    # first, with semantic results filling the rest, deduped by path.
    doc_results = repo.search_documents(conn, query, limit=body.limit) if query else []

    engine = request.app.state.engine
    embedding = engine.embed_text([body.query])[0].tolist()
    semantic_results = repo.search(conn, embedding, limit=body.limit, **date_kwargs)
    conn.close()

    seen_paths = set()
    merged = []
    for r in doc_results + semantic_results:
        if r["path"] in seen_paths:
            continue
        seen_paths.add(r["path"])
        merged.append(r)
        if len(merged) >= body.limit:
            break

    return {"query": body.query, "results": merged}


@router.get("/places")
def places(request: Request) -> dict:
    conn = repo.connect()
    result = repo.list_places(conn)
    conn.close()
    return {"places": result}


@router.get("/places/{place_name}/photos")
def place_photos(place_name: str) -> dict:
    conn = repo.connect()
    result = repo.place_photos(conn, place_name)
    conn.close()
    return {"results": result}


@router.get("/moods")
def moods() -> dict:
    conn = repo.connect()
    result = repo.list_moods(conn)
    conn.close()
    return {"moods": result}


@router.get("/moods/{mood}/photos")
def mood_photos(mood: str) -> dict:
    conn = repo.connect()
    result = repo.mood_photos(conn, mood)
    conn.close()
    return {"results": result}


@router.get("/documents")
def documents() -> dict:
    conn = repo.connect()
    result = repo.list_documents(conn)
    type_counts = repo.document_type_counts(conn)
    conn.close()
    return {"documents": result, "type_counts": type_counts}


@router.get("/on-this-day")
def on_this_day() -> dict:
    conn = repo.connect()
    today = datetime.now()
    result = repo.on_this_day_photos(conn, today.month, today.day)
    conn.close()
    return {"results": result, "month": today.month, "day": today.day}
