from __future__ import annotations

import re
import sqlite3
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

import numpy as np
import sqlite_vec

_BARE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _end_of_day_exclusive(date_to: str) -> str:
    """A bare 'YYYY-MM-DD' upper bound should include that whole day; since
    date_taken is an ISO datetime, string comparison would otherwise exclude
    it entirely (any timestamp that day sorts after the bare date string).
    Datetime date_to values are passed through unchanged."""
    if _BARE_DATE_RE.match(date_to):
        next_day = datetime.strptime(date_to, "%Y-%m-%d") + timedelta(days=1)
        return next_day.strftime("%Y-%m-%d")
    return date_to

from app.config import DB_PATH

_SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def _serialize_embedding(vector: list[float]) -> bytes:
    return struct.pack(f"{len(vector)}f", *vector)


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False: IndexingManager hands a connection created on
    # the FastAPI request thread off to its dedicated background worker
    # thread. That's a sequential handoff, never concurrent access from two
    # threads at once, so this is safe despite the flag's scary name.
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.enable_load_extension(False)
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA_PATH.read_text())
    return conn


def upsert_pending_photo(conn: sqlite3.Connection, path: str, size: int, mtime: float) -> int:
    """Insert a newly-seen file as pending, or reset an existing unchanged-path
    row to pending if its (size, mtime) changed. Returns the photo id."""
    row = conn.execute("SELECT id, size, mtime, status FROM photos WHERE path = ?", (path,)).fetchone()
    if row is None:
        cur = conn.execute(
            "INSERT INTO photos (path, size, mtime, status) VALUES (?, ?, ?, 'pending')",
            (path, size, mtime),
        )
        return cur.lastrowid
    # Also revives a soft-deleted row even when size/mtime are unchanged --
    # otherwise a file that reappears after a transient unmount (the exact
    # scenario soft-delete exists to tolerate) would stay stuck as 'deleted'
    # forever, since neither of the other two conditions would trip.
    if row["size"] != size or row["mtime"] != mtime or row["status"] == "deleted":
        conn.execute(
            "UPDATE photos SET size = ?, mtime = ?, status = 'pending', error_message = NULL WHERE id = ?",
            (size, mtime, row["id"]),
        )
    return row["id"]


def unchanged_paths(conn: sqlite3.Connection) -> set[str]:
    return {r["path"] for r in conn.execute("SELECT path FROM photos WHERE status != 'deleted'")}


def mark_missing_as_deleted(conn: sqlite3.Connection, seen_paths: set[str], under_root: str) -> None:
    rows = conn.execute(
        "SELECT id, path FROM photos WHERE path LIKE ? AND status != 'deleted'",
        (under_root.rstrip("\\/") + "%",),
    ).fetchall()
    for row in rows:
        if row["path"] not in seen_paths:
            conn.execute("UPDATE photos SET status = 'deleted' WHERE id = ?", (row["id"],))


def pending_photos(conn: sqlite3.Connection, limit: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT id, path FROM photos WHERE status = 'pending' LIMIT ?", (limit,)
    ).fetchall()


def mark_indexed(
    conn: sqlite3.Connection,
    photo_id: int,
    *,
    width: int,
    height: int,
    date_taken: str | None,
    gps_lat: float | None,
    gps_lon: float | None,
    place_name: str | None,
    thumbnail_path: str,
    embedding: list[float],
    ocr_text: str = "",
    is_document: bool = False,
    mood: str | None = None,
) -> None:
    # External-content FTS5 table (see schema.sql): DELETE must run BEFORE
    # photos.ocr_text is overwritten, not after -- for an external-content
    # table, DELETE determines what to remove from the inverted index by
    # reading the *current* content of the source row. Doing it after the
    # UPDATE means it reads the new text instead of the old one, silently
    # leaving stale entries in the index (found by testing: re-indexing a
    # photo left its old OCR text still matchable via FTS search).
    #
    # A plain `SELECT ... FROM photos_fts WHERE rowid=?` can't be used to
    # check "does an FTS entry exist" either: for an external-content table
    # it transparently reads through to the live `photos` row, so it reports
    # "found" for any existing photo id regardless of whether that id was
    # ever actually inserted into the FTS index -- a false positive that
    # reintroduces the corruption bug below.
    had_prior_ocr_text = conn.execute(
        "SELECT 1 FROM photos WHERE id = ? AND ocr_text IS NOT NULL", (photo_id,)
    ).fetchone() is not None
    if had_prior_ocr_text:
        # Deleting a rowid that was never inserted into an external-content
        # FTS5 table (i.e. every photo's first-ever index pass, guarded
        # against by the check above) corrupts the whole database file on
        # this SQLite build, not just a logical no-op -- reproduced in
        # isolation outside the app before landing this guard.
        conn.execute("DELETE FROM photos_fts WHERE rowid = ?", (photo_id,))

    conn.execute(
        """UPDATE photos SET width = ?, height = ?, date_taken = ?, gps_lat = ?, gps_lon = ?,
           place_name = ?, thumbnail_path = ?, indexed_at = ?, status = 'indexed', error_message = NULL,
           ocr_text = ?, is_document = ?, mood = ?
           WHERE id = ?""",
        (width, height, date_taken, gps_lat, gps_lon, place_name, thumbnail_path,
         datetime.now(timezone.utc).isoformat(), ocr_text or None, int(is_document), mood, photo_id),
    )
    if ocr_text:
        conn.execute("INSERT INTO photos_fts (rowid, ocr_text) VALUES (?, ?)", (photo_id, ocr_text))

    conn.execute("DELETE FROM embeddings WHERE photo_id = ?", (photo_id,))
    conn.execute(
        "INSERT INTO embeddings (photo_id, embedding) VALUES (?, ?)",
        (photo_id, _serialize_embedding(embedding)),
    )


def mark_error(conn: sqlite3.Connection, photo_id: int, message: str) -> None:
    conn.execute(
        "UPDATE photos SET status = 'error', error_message = ? WHERE id = ?",
        (message, photo_id),
    )


def search(
    conn: sqlite3.Connection,
    query_embedding: list[float],
    limit: int = 20,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    place: str | None = None,
) -> list[dict]:
    # The vec0 KNN clause (MATCH ... AND k = ...) is kept isolated in its own
    # subquery -- filtering it directly by a joined column risks confusing
    # sqlite-vec's virtual table query planner. Over-fetching k and filtering
    # + re-limiting afterward means a soft-deleted photo occupying a top-k
    # slot doesn't silently shrink the result count below `limit`.
    #
    # When a date/place filter is active, a small over-fetch isn't enough:
    # a highly selective filter (e.g. one specific place among thousands of
    # photos) can easily match zero rows within even a few hundred nearest
    # neighbors, even though matching photos exist elsewhere in the ranking
    # (post-filtering-after-ANN recall problem). In that case fetch (up to)
    # every indexed row -- brute-force KNN over the plan's ~100k-photo
    # target is still on the order of ~100ms, so this stays cheap.
    if date_from or date_to or place:
        fetch_k = conn.execute("SELECT COUNT(*) FROM photos WHERE status = 'indexed'").fetchone()[0]
        fetch_k = max(fetch_k, 1)
    else:
        fetch_k = max(limit * 8, limit + 40)

    conditions = ["p.status = 'indexed'"]
    params: list = [_serialize_embedding(query_embedding), fetch_k]
    if date_from:
        conditions.append("p.date_taken >= ?")
        params.append(date_from)
    if date_to:
        conditions.append("p.date_taken < ?")
        params.append(_end_of_day_exclusive(date_to))
    if place:
        conditions.append("p.place_name = ?")
        params.append(place)
    params.append(limit)

    rows = conn.execute(
        f"""
        SELECT p.id AS photo_id, p.path, p.date_taken, p.place_name, p.thumbnail_path, e.distance
        FROM (
            SELECT photo_id, distance FROM embeddings WHERE embedding MATCH ? AND k = ?
        ) e
        JOIN photos p ON p.id = e.photo_id
        WHERE {' AND '.join(conditions)}
        ORDER BY e.distance
        LIMIT ?
        """,
        params,
    ).fetchall()
    return [dict(r) for r in rows]


def list_places(conn: sqlite3.Connection) -> list[dict]:
    """One card per distinct place: name, photo count, and a representative
    thumbnail (the most recently taken photo at that place)."""
    rows = conn.execute(
        """SELECT place_name, COUNT(*) AS photo_count,
                  (SELECT thumbnail_path FROM photos p2
                   WHERE p2.place_name = p1.place_name AND p2.status = 'indexed'
                   ORDER BY p2.date_taken DESC LIMIT 1) AS representative_thumbnail_path
           FROM photos p1
           WHERE status = 'indexed' AND place_name IS NOT NULL
           GROUP BY place_name
           ORDER BY photo_count DESC"""
    ).fetchall()
    return [dict(r) for r in rows]


def find_place_by_query(conn: sqlite3.Connection, query: str) -> str | None:
    """Case-insensitive substring match against known place names, so typing
    a place in the main search box finds photos there directly."""
    row = conn.execute(
        """SELECT DISTINCT place_name FROM photos
           WHERE status = 'indexed' AND place_name IS NOT NULL AND LOWER(place_name) LIKE ?
           LIMIT 1""",
        (f"%{query.strip().lower()}%",),
    ).fetchone()
    return row["place_name"] if row else None


def list_moods(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """SELECT mood, COUNT(*) AS photo_count,
                  (SELECT thumbnail_path FROM photos p2
                   WHERE p2.mood = p1.mood AND p2.status = 'indexed'
                   ORDER BY p2.date_taken DESC LIMIT 1) AS representative_thumbnail_path
           FROM photos p1
           WHERE status = 'indexed' AND mood IS NOT NULL
           GROUP BY mood
           ORDER BY photo_count DESC"""
    ).fetchall()
    return [dict(r) for r in rows]


def find_mood_by_query(conn: sqlite3.Connection, query: str) -> str | None:
    row = conn.execute(
        "SELECT DISTINCT mood FROM photos WHERE status = 'indexed' AND LOWER(mood) = ? LIMIT 1",
        (query.strip().lower(),),
    ).fetchone()
    return row["mood"] if row else None


def _filtered_photos_by_column(
    conn: sqlite3.Connection,
    column: str,
    value: str,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    place: str | None = None,
) -> list[dict]:
    conditions = [f"{column} = ?", "status = 'indexed'"]
    params: list = [value]
    if date_from:
        conditions.append("date_taken >= ?")
        params.append(date_from)
    if date_to:
        conditions.append("date_taken < ?")
        params.append(_end_of_day_exclusive(date_to))
    if place:
        conditions.append("place_name = ?")
        params.append(place)
    rows = conn.execute(
        f"""SELECT id AS photo_id, path, date_taken, place_name, thumbnail_path FROM photos
            WHERE {' AND '.join(conditions)}
            ORDER BY date_taken DESC""",
        params,
    ).fetchall()
    return [dict(r) for r in rows]


def mood_photos(conn: sqlite3.Connection, mood: str, **filters) -> list[dict]:
    return _filtered_photos_by_column(conn, "mood", mood, **filters)


def place_photos(conn: sqlite3.Connection, place_name: str, **filters) -> list[dict]:
    return _filtered_photos_by_column(conn, "place_name", place_name, **filters)


def list_documents(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """SELECT id AS photo_id, path, date_taken, thumbnail_path,
                  substr(ocr_text, 1, 160) AS text_snippet
           FROM photos
           WHERE status = 'indexed' AND is_document = 1
           ORDER BY date_taken DESC"""
    ).fetchall()
    return [dict(r) for r in rows]


def search_documents(conn: sqlite3.Connection, query: str, limit: int = 40) -> list[dict]:
    """FTS5 full-text search over OCR'd document/screenshot text. The query
    is wrapped as a quoted phrase so arbitrary user input (hyphens, quotes,
    words like AND/OR/NOT) can't be parsed as FTS5 query-syntax operators."""
    fts_query = '"' + query.replace('"', '""') + '"'
    rows = conn.execute(
        """SELECT p.id AS photo_id, p.path, p.date_taken, p.place_name, p.thumbnail_path,
                  substr(p.ocr_text, 1, 160) AS text_snippet
           FROM photos_fts f
           JOIN photos p ON p.id = f.rowid
           WHERE photos_fts MATCH ? AND p.status = 'indexed'
           ORDER BY rank
           LIMIT ?""",
        (fts_query, limit),
    ).fetchall()
    return [dict(r) for r in rows]


# OpenCV's official SFace sample uses 0.363 as the "same person" cosine
# similarity threshold; embeddings are stored L2-normalized so a plain dot
# product is the cosine similarity directly.
FACE_MATCH_THRESHOLD = 0.363


def clear_faces_for_photo(conn: sqlite3.Connection, photo_id: int) -> None:
    """Removes this photo's face rows (re-indexing a changed photo shouldn't
    accumulate duplicate face detections) and decrements affected people's
    face_count. Call before inserting freshly-detected faces."""
    rows = conn.execute("SELECT person_id FROM faces WHERE photo_id = ?", (photo_id,)).fetchall()
    for row in rows:
        if row["person_id"] is not None:
            conn.execute("UPDATE people SET face_count = face_count - 1 WHERE id = ?", (row["person_id"],))
    conn.execute("DELETE FROM faces WHERE photo_id = ?", (photo_id,))


def match_person(conn: sqlite3.Connection, embedding) -> int | None:
    """Brute-force nearest-match against all people's representative
    embedding. Fine at this scale (a personal library has tens of distinct
    people, not thousands) -- see the schema.sql comment on `people`."""
    rows = conn.execute("SELECT id, representative_embedding FROM people").fetchall()
    best_id, best_sim = None, FACE_MATCH_THRESHOLD
    for row in rows:
        rep = np.frombuffer(row["representative_embedding"], dtype=np.float32)
        sim = float(np.dot(rep, embedding))
        if sim >= best_sim:
            best_id, best_sim = row["id"], sim
    return best_id


def create_person(conn: sqlite3.Connection, embedding) -> int:
    """Thumbnail path is set via set_person_thumbnail() right after this
    returns -- the thumbnail filename is keyed on this person's id, so the
    id has to exist first (see worker.py's _match_or_create_person)."""
    cur = conn.execute(
        """INSERT INTO people (name, representative_thumbnail_path, representative_embedding, face_count, created_at)
           VALUES (NULL, NULL, ?, 0, ?)""",
        (_serialize_embedding(embedding.tolist()), datetime.now(timezone.utc).isoformat()),
    )
    return cur.lastrowid


def set_person_thumbnail(conn: sqlite3.Connection, person_id: int, thumbnail_path: str) -> None:
    conn.execute("UPDATE people SET representative_thumbnail_path = ? WHERE id = ?", (thumbnail_path, person_id))


def add_face(conn: sqlite3.Connection, photo_id: int, person_id: int, score: float) -> None:
    conn.execute("INSERT INTO faces (photo_id, person_id, score) VALUES (?, ?, ?)", (photo_id, person_id, score))
    conn.execute("UPDATE people SET face_count = face_count + 1 WHERE id = ?", (person_id,))


def list_people(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """SELECT id, name, representative_thumbnail_path, face_count
           FROM people WHERE face_count > 0
           ORDER BY face_count DESC"""
    ).fetchall()
    return [dict(r) for r in rows]


def rename_person(conn: sqlite3.Connection, person_id: int, name: str | None) -> None:
    conn.execute("UPDATE people SET name = ? WHERE id = ?", (name, person_id))


def find_person_by_name(conn: sqlite3.Connection, query: str) -> dict | None:
    """Case-insensitive substring match, used so typing a name in the main
    search box finds that person's photos directly."""
    row = conn.execute(
        "SELECT id, name FROM people WHERE name IS NOT NULL AND name != '' AND LOWER(name) LIKE ? LIMIT 1",
        (f"%{query.strip().lower()}%",),
    ).fetchone()
    return dict(row) if row else None


def person_photos(
    conn: sqlite3.Connection,
    person_id: int,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    place: str | None = None,
) -> list[dict]:
    conditions = ["f.person_id = ?", "p.status = 'indexed'"]
    params: list = [person_id]
    if date_from:
        conditions.append("p.date_taken >= ?")
        params.append(date_from)
    if date_to:
        conditions.append("p.date_taken < ?")
        params.append(_end_of_day_exclusive(date_to))
    if place:
        conditions.append("p.place_name = ?")
        params.append(place)

    rows = conn.execute(
        f"""SELECT DISTINCT p.id AS photo_id, p.path, p.date_taken, p.place_name, p.thumbnail_path
            FROM faces f
            JOIN photos p ON p.id = f.photo_id
            WHERE {' AND '.join(conditions)}
            ORDER BY p.date_taken DESC""",
        params,
    ).fetchall()
    return [dict(r) for r in rows]


VALID_COLLECTION_KINDS = {"people", "places", "moods", "documents"}


def create_collection(conn: sqlite3.Connection, kind: str, name: str) -> dict:
    """Idempotent on (kind, name): re-creating with the same name returns the
    existing collection rather than erroring, so the frontend's "type a new
    name or pick an existing one" combo box can't accidentally collide."""
    existing = conn.execute(
        "SELECT id, kind, name, representative_thumbnail_path FROM collections WHERE kind = ? AND name = ?",
        (kind, name),
    ).fetchone()
    if existing:
        return dict(existing)
    cur = conn.execute(
        "INSERT INTO collections (kind, name, representative_thumbnail_path, created_at) VALUES (?, ?, NULL, ?)",
        (kind, name, datetime.now(timezone.utc).isoformat()),
    )
    return {"id": cur.lastrowid, "kind": kind, "name": name, "representative_thumbnail_path": None}


def list_collections(conn: sqlite3.Connection, kind: str) -> list[dict]:
    rows = conn.execute(
        """SELECT c.id, c.name, c.representative_thumbnail_path,
                  COUNT(cp.photo_id) AS photo_count
           FROM collections c
           LEFT JOIN collection_photos cp ON cp.collection_id = c.id
           WHERE c.kind = ?
           GROUP BY c.id
           ORDER BY c.name""",
        (kind,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_collection(conn: sqlite3.Connection, collection_id: int) -> dict | None:
    row = conn.execute("SELECT id, kind, name FROM collections WHERE id = ?", (collection_id,)).fetchone()
    return dict(row) if row else None


def delete_collection(conn: sqlite3.Connection, collection_id: int) -> None:
    """Removes the album and its photo associations only -- never touches
    the `photos` rows or the underlying files."""
    conn.execute("DELETE FROM collection_photos WHERE collection_id = ?", (collection_id,))
    conn.execute("DELETE FROM collections WHERE id = ?", (collection_id,))


def add_photos_to_collection(conn: sqlite3.Connection, collection_id: int, photo_ids: list[int]) -> None:
    now = datetime.now(timezone.utc).isoformat()
    for photo_id in photo_ids:
        conn.execute(
            "INSERT OR IGNORE INTO collection_photos (collection_id, photo_id, added_at) VALUES (?, ?, ?)",
            (collection_id, photo_id, now),
        )
    # Backfill a representative thumbnail the first time this collection
    # actually gets a photo (it starts out empty/thumbnail-less).
    row = conn.execute(
        "SELECT representative_thumbnail_path FROM collections WHERE id = ?", (collection_id,)
    ).fetchone()
    if row and row["representative_thumbnail_path"] is None and photo_ids:
        thumb = conn.execute("SELECT thumbnail_path FROM photos WHERE id = ?", (photo_ids[0],)).fetchone()
        if thumb:
            conn.execute(
                "UPDATE collections SET representative_thumbnail_path = ? WHERE id = ?",
                (thumb["thumbnail_path"], collection_id),
            )


def remove_photos_from_collection(conn: sqlite3.Connection, collection_id: int, photo_ids: list[int]) -> None:
    for photo_id in photo_ids:
        conn.execute(
            "DELETE FROM collection_photos WHERE collection_id = ? AND photo_id = ?", (collection_id, photo_id)
        )
    # If the collection is now empty, clear the stale representative
    # thumbnail rather than pointing at a photo that's no longer in it.
    remaining = conn.execute(
        "SELECT COUNT(*) FROM collection_photos WHERE collection_id = ?", (collection_id,)
    ).fetchone()[0]
    if remaining == 0:
        conn.execute("UPDATE collections SET representative_thumbnail_path = NULL WHERE id = ?", (collection_id,))


def collection_photos(conn: sqlite3.Connection, collection_id: int) -> list[dict]:
    rows = conn.execute(
        """SELECT p.id AS photo_id, p.path, p.date_taken, p.place_name, p.thumbnail_path
           FROM collection_photos cp
           JOIN photos p ON p.id = cp.photo_id
           WHERE cp.collection_id = ? AND p.status = 'indexed'
           ORDER BY cp.added_at DESC""",
        (collection_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def add_scan_folder(conn: sqlite3.Connection, path: str) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO scan_folders (path, added_at) VALUES (?, ?)",
        (path, datetime.now(timezone.utc).isoformat()),
    )


def list_scan_folders(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """SELECT sf.id, sf.path, sf.added_at,
                  (SELECT COUNT(*) FROM photos p
                   WHERE p.path LIKE sf.path || '%' AND p.status = 'indexed') AS photo_count
           FROM scan_folders sf
           ORDER BY sf.added_at"""
    ).fetchall()
    return [dict(r) for r in rows]


def remove_scan_folder(conn: sqlite3.Connection, folder_id: int) -> str | None:
    """Unwatches the folder and soft-deletes every photo under it (the same
    'deleted' status a file getting removed from disk would produce) so it
    stops showing up anywhere in the library -- reversible by re-adding the
    same folder, since upsert_pending_photo revives 'deleted' rows on
    rescan."""
    row = conn.execute("SELECT path FROM scan_folders WHERE id = ?", (folder_id,)).fetchone()
    if row is None:
        return None
    path = row["path"]
    conn.execute("DELETE FROM scan_folders WHERE id = ?", (folder_id,))
    conn.execute(
        "UPDATE photos SET status = 'deleted' WHERE path LIKE ? AND status != 'deleted'",
        (path.rstrip("\\/") + "%",),
    )
    return path


def on_this_day_photos(conn: sqlite3.Connection, month: int, day: int) -> list[dict]:
    rows = conn.execute(
        """SELECT id AS photo_id, path, date_taken, place_name, thumbnail_path
           FROM photos
           WHERE status = 'indexed' AND date_taken IS NOT NULL
             AND CAST(strftime('%m', date_taken) AS INTEGER) = ?
             AND CAST(strftime('%d', date_taken) AS INTEGER) = ?
           ORDER BY date_taken DESC""",
        (month, day),
    ).fetchall()
    return [dict(r) for r in rows]


def soft_delete_photo(conn: sqlite3.Connection, photo_id: int) -> bool:
    row = conn.execute("SELECT id FROM photos WHERE id = ? AND status != 'deleted'", (photo_id,)).fetchone()
    if row is None:
        return False
    conn.execute("UPDATE photos SET status = 'deleted' WHERE id = ?", (photo_id,))
    return True


# Near-duplicate similarity threshold on L2-normalized CLIP embeddings (dot
# product == cosine similarity). 0.97 catches re-saves/re-crops/near-identical
# burst shots without flagging merely-similar-looking distinct photos.
DUPLICATE_SIMILARITY_THRESHOLD = 0.97


def find_duplicate_groups(conn: sqlite3.Connection, threshold: float = DUPLICATE_SIMILARITY_THRESHOLD) -> list[list[dict]]:
    """Brute-force chunked cosine-similarity clustering over every indexed
    embedding -- fine up to the tens of thousands of photos (numpy BLAS
    matmul in chunks, not a per-row SQL KNN call, which would be far too slow
    at this row count). Beyond that a real ANN index would be needed; not
    worth the complexity for a v1 personal-library-scale feature."""
    rows = conn.execute(
        """SELECT p.id AS photo_id, p.path, p.thumbnail_path, p.date_taken, e.embedding
           FROM embeddings e JOIN photos p ON p.id = e.photo_id
           WHERE p.status = 'indexed'"""
    ).fetchall()
    n = len(rows)
    if n < 2:
        return []

    vecs = np.stack([np.frombuffer(r["embedding"], dtype=np.float32) for r in rows])

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    CHUNK = 512
    for start in range(0, n, CHUNK):
        end = min(start + CHUNK, n)
        sims = vecs[start:end] @ vecs.T  # (chunk, n) cosine similarity
        for local_i in range(end - start):
            i = start + local_i
            matches = np.where(sims[local_i, i + 1:] >= threshold)[0] + (i + 1)
            for j in matches:
                union(i, int(j))

    groups: dict[int, list[int]] = {}
    for idx in range(n):
        root = find(idx)
        groups.setdefault(root, []).append(idx)

    result = []
    for idx_group in groups.values():
        if len(idx_group) < 2:
            continue
        photos = []
        for i in idx_group:
            photo = dict(rows[i])
            photo.pop("embedding", None)
            photos.append(photo)
        photos.sort(key=lambda p: (p["date_taken"] or "", p["photo_id"]))
        result.append(photos)
    result.sort(key=lambda g: -len(g))
    return result


def job_status(conn: sqlite3.Connection) -> dict:
    row = conn.execute(
        """SELECT
             COUNT(*) AS total,
             SUM(CASE WHEN status = 'indexed' THEN 1 ELSE 0 END) AS indexed,
             SUM(CASE WHEN status = 'pending' THEN 1 ELSE 0 END) AS pending,
             SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END) AS errors
           FROM photos WHERE status != 'deleted'"""
    ).fetchone()
    return dict(row)
