from __future__ import annotations

import re
import sqlite3
import struct
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

import numpy as np
import sqlite_vec
from PIL import Image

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
from app.indexing import exif, hashing
from app.indexing.bktree import BKTree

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
    _migrate(conn)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Additive-only schema migrations for databases created before a column
    existed. `CREATE TABLE IF NOT EXISTS` in schema.sql never alters an
    existing table, so new `photos` columns are added here. Safe to run on
    every connect(): each step checks first."""
    photo_cols = {r["name"] for r in conn.execute("PRAGMA table_info(photos)")}
    if "file_hash" not in photo_cols:
        conn.execute("ALTER TABLE photos ADD COLUMN file_hash TEXT")
    if "phash" not in photo_cols:
        conn.execute("ALTER TABLE photos ADD COLUMN phash BLOB")
    if "capture_sig" not in photo_cols:
        conn.execute("ALTER TABLE photos ADD COLUMN capture_sig TEXT")
    if "ocr_region_count" not in photo_cols:
        conn.execute("ALTER TABLE photos ADD COLUMN ocr_region_count INTEGER")
    if "doc_type" not in photo_cols:
        conn.execute("ALTER TABLE photos ADD COLUMN doc_type TEXT")

    face_cols = {r["name"] for r in conn.execute("PRAGMA table_info(faces)")}
    if "embedding" not in face_cols:
        conn.execute("ALTER TABLE faces ADD COLUMN embedding BLOB")

    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_photos_file_hash ON photos(file_hash)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_photos_capture_sig ON photos(capture_sig)"
    )
    conn.commit()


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
    ocr_region_count: int | None = None,
    doc_type: str | None = None,
    mood: str | None = None,
    file_hash: str | None = None,
    phash: int | None = None,
    capture_sig: str | None = None,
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
           ocr_text = ?, is_document = ?, ocr_region_count = ?, doc_type = ?, mood = ?,
           file_hash = ?, phash = ?, capture_sig = ?
           WHERE id = ?""",
        (width, height, date_taken, gps_lat, gps_lon, place_name, thumbnail_path,
         datetime.now(timezone.utc).isoformat(), ocr_text or None, int(is_document),
         ocr_region_count, doc_type, mood,
         file_hash, hashing.phash_to_blob(phash) if phash is not None else None,
         capture_sig, photo_id),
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
                   WHERE p2.mood = p1.mood AND p2.status = 'indexed' AND p2.is_document = 0
                   ORDER BY p2.date_taken DESC LIMIT 1) AS representative_thumbnail_path
           FROM photos p1
           WHERE status = 'indexed' AND mood IS NOT NULL AND is_document = 0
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
    exclude_documents: bool = False,
) -> list[dict]:
    conditions = [f"{column} = ?", "status = 'indexed'"]
    params: list = [value]
    if exclude_documents:
        conditions.append("is_document = 0")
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
    return _filtered_photos_by_column(conn, "mood", mood, exclude_documents=True, **filters)


def place_photos(conn: sqlite3.Connection, place_name: str, **filters) -> list[dict]:
    return _filtered_photos_by_column(conn, "place_name", place_name, **filters)


def list_documents(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """SELECT id AS photo_id, path, date_taken, thumbnail_path, doc_type,
                  substr(ocr_text, 1, 160) AS text_snippet
           FROM photos
           WHERE status = 'indexed' AND is_document = 1
           ORDER BY date_taken DESC"""
    ).fetchall()
    return [dict(r) for r in rows]


def document_type_counts(conn: sqlite3.Connection) -> list[dict]:
    """{doc_type, photo_count} for the Documents view's filter chips. An
    untyped document (pre-reclassify, or the classifier declined) is 'other'."""
    rows = conn.execute(
        """SELECT COALESCE(doc_type, 'other') AS doc_type, COUNT(*) AS photo_count
           FROM photos WHERE status = 'indexed' AND is_document = 1
           GROUP BY COALESCE(doc_type, 'other')
           ORDER BY photo_count DESC"""
    ).fetchall()
    return [dict(r) for r in rows]


def reclassify_documents(
    conn: sqlite3.Connection,
    doc_classifier,
    mood_classifier,
    *,
    should_continue=None,
    on_progress=None,
) -> int:
    """One-time pass for libraries indexed before the CLIP document gate /
    sub-types existed (marked by ocr_region_count IS NULL). Uses the stored
    embedding only -- no image decode, no OCR. Can only *demote* a document
    (promoting one would need OCR), which is exactly what's wanted: it clears
    the camera-LCD / signboard / watermarked-photo false positives. Recomputes
    a mood for anything it demotes. Commits every 500 rows. Returns rows touched."""
    todo = conn.execute(
        """SELECT p.id, p.is_document, p.mood, e.embedding
           FROM photos p JOIN embeddings e ON e.photo_id = p.id
           WHERE p.status = 'indexed' AND p.ocr_region_count IS NULL"""
    ).fetchall()
    total = len(todo)
    done = 0
    for row in todo:
        if should_continue is not None and not should_continue():
            break
        emb = np.frombuffer(row["embedding"], dtype=np.float32)
        was_doc = bool(row["is_document"])
        clip_is_doc, doc_type = doc_classifier.classify(emb)
        new_doc = was_doc and clip_is_doc
        if new_doc:
            new_mood, new_type, marker = None, doc_type, 6
        else:
            new_mood = row["mood"] or mood_classifier.classify(emb)
            new_type, marker = None, 0
        conn.execute(
            "UPDATE photos SET is_document = ?, doc_type = ?, mood = ?, ocr_region_count = ? WHERE id = ?",
            (int(new_doc), new_type, new_mood, marker, row["id"]),
        )
        done += 1
        if done % 500 == 0:
            conn.commit()
            if on_progress:
                on_progress(done, total)
    conn.commit()
    if on_progress:
        on_progress(done, total)
    return done


_FTS_TOKEN_RE = re.compile(r"\w+", re.UNICODE)

# Colloquial <-> formal spellings for common documents: the OCR text carries
# the formal wording printed on the document ("AADHAAR", "PERMANENT ACCOUNT
# NUMBER"), people search the everyday term ("aadhar card", "pan"). Each key
# is matched case-insensitively as a whole word; its values are added to the
# MATCH expression so either spelling finds the document. Multi-word values
# become quoted phrases.
_FTS_ALIASES = {
    "aadhar": ("aadhaar", "uidai"),
    "aadhaar": ("aadhar", "uidai"),
    "pan": ("permanent account number",),
    "gst": ("gstin",),
    "gstin": ("gst",),
    "voterid": ("epic", "elector"),
    "license": ("licence",),
    "licence": ("license",),
}


def _build_fts_query(query: str) -> str | None:
    """Turn free-text into an FTS5 MATCH expression.

    Each word becomes a **prefix** term (`"invoic"*` matches "invoice") and
    the terms are OR-ed, so "electricity bill" surfaces any document
    mentioning either word -- bm25 `rank` still floats documents matching
    more terms to the top. Known document aliases (see `_FTS_ALIASES`) are
    expanded in. Every term is quoted so hyphens / quotes / literal
    AND/OR/NOT in user input can't be parsed as FTS5 operators. Returns None
    when there's nothing to search on.
    """
    tokens = [t for t in _FTS_TOKEN_RE.findall(query.lower()) if len(t) >= 2]
    if not tokens:
        return None

    parts: list[str] = []
    for t in tokens:
        t = t.replace('"', "")
        parts.append(f'"{t}"*')
        for alias in _FTS_ALIASES.get(t, ()):  # noqa: B905 -- alias is trusted
            alias = alias.replace('"', "")
            parts.append(f'"{alias}"*' if " " not in alias else f'"{alias}"')

    # dedupe, preserve order
    seen: set[str] = set()
    ordered = [p for p in parts if not (p in seen or seen.add(p))]
    return " OR ".join(ordered)


def search_documents(conn: sqlite3.Connection, query: str, limit: int = 40) -> list[dict]:
    """FTS5 full-text search over OCR'd document/screenshot text -- prefix +
    OR matching per word (see _build_fts_query)."""
    fts_query = _build_fts_query(query)
    if fts_query is None:
        return []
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


def add_face(conn: sqlite3.Connection, photo_id: int, person_id: int, score: float, embedding=None) -> None:
    emb_blob = _serialize_embedding(embedding.tolist()) if embedding is not None else None
    conn.execute(
        "INSERT INTO faces (photo_id, person_id, score, embedding) VALUES (?, ?, ?, ?)",
        (photo_id, person_id, score, emb_blob),
    )
    conn.execute("UPDATE people SET face_count = face_count + 1 WHERE id = ?", (person_id,))


def _person_centroid(conn: sqlite3.Connection, person_ids: list[int]) -> np.ndarray | None:
    """Mean of every stored face embedding across `person_ids`, L2-normalized.
    Falls back to averaging the people's representative_embedding for rows
    with no stored per-face vector (pre-migration data). None if nothing usable."""
    vecs: list[np.ndarray] = []
    ph = ",".join("?" * len(person_ids))
    for row in conn.execute(f"SELECT embedding FROM faces WHERE person_id IN ({ph}) AND embedding IS NOT NULL", person_ids):
        vecs.append(np.frombuffer(row["embedding"], dtype=np.float32))
    covered = {
        r["id"]
        for r in conn.execute(
            f"SELECT DISTINCT person_id AS id FROM faces WHERE person_id IN ({ph}) AND embedding IS NOT NULL",
            person_ids,
        )
    }
    for row in conn.execute(
        f"SELECT id, representative_embedding, face_count FROM people WHERE id IN ({ph})", person_ids
    ):
        if row["id"] in covered:
            continue
        rep = np.frombuffer(row["representative_embedding"], dtype=np.float32)
        vecs.extend([rep] * max(1, int(row["face_count"] or 1)))
    if not vecs:
        return None
    mean = np.mean(np.stack(vecs), axis=0)
    norm = np.linalg.norm(mean)
    return (mean / norm).astype(np.float32) if norm > 0 else mean.astype(np.float32)


def delete_person(conn: sqlite3.Connection, person_id: int) -> str | None:
    """Remove a person cluster entirely: drop its face detections and the
    person row. The photos themselves are untouched. Returns the person's
    thumbnail path (for the caller to unlink) or None if no such person."""
    row = conn.execute("SELECT representative_thumbnail_path FROM people WHERE id = ?", (person_id,)).fetchone()
    if row is None:
        return None
    conn.execute("DELETE FROM faces WHERE person_id = ?", (person_id,))
    conn.execute("DELETE FROM people WHERE id = ?", (person_id,))
    return row["representative_thumbnail_path"]


def merge_people(conn: sqlite3.Connection, target_id: int, source_ids: list[int]) -> dict:
    """Fold `source_ids` into `target_id`: reassign their face detections,
    rebuild the target's representative embedding from the combined faces,
    and delete the source person rows. Returns
    {id, face_count, removed_thumbnails}. Raises ValueError on a bad id."""
    ids = [target_id] + [s for s in source_ids if s != target_id]
    found = {r["id"]: dict(r) for r in conn.execute(
        f"SELECT id, representative_thumbnail_path FROM people WHERE id IN ({','.join('?' * len(ids))})", ids
    )}
    missing = [i for i in ids if i not in found]
    if missing:
        raise ValueError(f"unknown person id(s): {missing}")
    sources = [i for i in ids if i != target_id]
    if not sources:
        raise ValueError("merge needs at least one source distinct from the target")

    centroid = _person_centroid(conn, ids)

    ph = ",".join("?" * len(sources))
    conn.execute(f"UPDATE faces SET person_id = ? WHERE person_id IN ({ph})", [target_id, *sources])
    conn.execute(f"DELETE FROM people WHERE id IN ({ph})", sources)

    total = conn.execute("SELECT COUNT(*) FROM faces WHERE person_id = ?", (target_id,)).fetchone()[0]
    if centroid is not None:
        conn.execute(
            "UPDATE people SET representative_embedding = ?, face_count = ? WHERE id = ?",
            (_serialize_embedding(centroid.tolist()), total, target_id),
        )
    else:
        conn.execute("UPDATE people SET face_count = ? WHERE id = ?", (total, target_id))

    return {
        "id": target_id,
        "face_count": total,
        "removed_thumbnails": [found[s]["representative_thumbnail_path"] for s in sources if found[s]["representative_thumbnail_path"]],
    }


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


def reset_library(conn: sqlite3.Connection, *, keep_folders: bool = True, keep_collections: bool = True) -> dict:
    """Wipe the whole index -- every photo row, face, person, embedding,
    thumbnail -- so the next scan re-processes everything from scratch with
    the current pipeline. Original photo files are never touched. Dev/testing
    aid: there's no other way to re-run face *detection* or re-OCR an already
    indexed library.

    Returns {folders: [paths], counts: {...before...}}."""
    from app.config import THUMBNAILS_DIR

    before = {
        "photos": conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0],
        "people": conn.execute("SELECT COUNT(*) FROM people").fetchone()[0],
    }
    folders = [r["path"] for r in conn.execute("SELECT path FROM scan_folders ORDER BY id")]

    conn.execute("DELETE FROM faces")
    conn.execute("DELETE FROM people")
    conn.execute("DELETE FROM embeddings")
    conn.execute("DELETE FROM collection_photos")
    # external-content FTS5: the safe full clear (a plain DELETE on unmatched
    # rowids corrupts the file -- see mark_indexed's comment).
    conn.execute("INSERT INTO photos_fts(photos_fts) VALUES('delete-all')")
    conn.execute("DELETE FROM photos")
    if not keep_collections:
        conn.execute("DELETE FROM collections")
    if not keep_folders:
        conn.execute("DELETE FROM scan_folders")
        folders = []
    conn.commit()

    removed = 0
    try:
        for f in THUMBNAILS_DIR.glob("*.jpg"):
            try:
                f.unlink()
                removed += 1
            except OSError:
                pass
    except OSError:
        pass

    return {"folders": folders, "counts": {**before, "thumbnails_removed": removed}}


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


def restore_photo(conn: sqlite3.Connection, photo_id: int) -> bool:
    """Flip a soft-deleted row back to indexed (duplicate-removal undo). The
    embedding / faces / OCR are all still there, so nothing needs re-indexing."""
    row = conn.execute("SELECT id, status FROM photos WHERE id = ?", (photo_id,)).fetchone()
    if row is None:
        return False
    if row["status"] == "deleted":
        conn.execute("UPDATE photos SET status = 'indexed' WHERE id = ?", (photo_id,))
    return True


# "similar" tier -- burst frames / the same scene shot twice. CLIP alone at
# 0.97 flagged genuinely different photos (same person, same outfit/room,
# different expression), so a pair now needs ALL of:
#   - CLIP cosine >= DUPLICATE_SIMILARITY_THRESHOLD  (semantic near-identity)
#   - pHash Hamming <= SIMILAR_PHASH_MAX_DISTANCE     (same pixel layout)
#   - capture times within SIMILAR_TIME_GAP_SECONDS   (same moment; skipped
#                                                      when either timestamp
#                                                      is missing)
DUPLICATE_SIMILARITY_THRESHOLD = 0.985
SIMILAR_PHASH_MAX_DISTANCE = 14
SIMILAR_TIME_GAP_SECONDS = 10
# Max Hamming distance (of 64 bits) for two pHashes to count as the same image
# re-encoded/resized. 6 is the usual sweet spot; 0 == byte-identical pixels.
PHASH_MAX_DISTANCE = 6
# "capture" tier corroboration: two files with the same EXIF signature are
# only grouped if their pHashes are also within this -- real RAW/JPEG/HEIC
# renditions of one shot have near-identical pHash, whereas two different
# frames that merely share a whole-second timestamp (camera wrote no
# sub-second field) do not.
CAPTURE_PHASH_MAX_DISTANCE = 16


def _union_find(n: int):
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

    return find, union


def _clusters_from_pairs(n: int, pairs: list[tuple[int, int]]) -> list[list[int]]:
    find, union = _union_find(n)
    for a, b in pairs:
        union(a, b)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return [g for g in groups.values() if len(g) >= 2]


_ORIGINAL_UNLIKELY_HINTS = ("screenshot", "screen shot", "screen_shot", "whatsapp", "-edited", "_edited", "(copy)", " copy.")


def _human_bytes(n: int | None) -> str:
    n = n or 0
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def _photo_facts(p: dict) -> dict:
    """The comparable attributes the UI shows on every file in a group."""
    w, h = p.get("width") or 0, p.get("height") or 0
    return {
        "resolution": f"{w} × {h}" if w and h else None,
        "megapixels": round(w * h / 1_000_000, 1) if w and h else None,
        "size_human": _human_bytes(p.get("size")),
        "has_date": bool(p.get("date_taken")),
        "has_gps": p.get("gps_lat") is not None,
        "folder": (p.get("path") or "").replace("\\", "/").rsplit("/", 1)[0].rsplit("/", 1)[-1] or None,
    }


def _pick_keeper(photos: list[dict], tier: str) -> None:
    """Set `keep` (bool) on exactly one photo, plus transparent reasoning:
      - every photo gets `facts` (resolution / mp / size / date / gps / folder)
      - the keeper gets `keep_reason` (why it won vs the rest)
      - every non-keeper gets `dup_note` (why it wasn't chosen)

    Keeper preference: real capture date, GPS, highest resolution, largest
    file; screenshots / chat re-saves / edited copies are penalised."""
    best_i, best_score = 0, None
    for i, p in enumerate(photos):
        name = (p.get("path") or "").lower()
        mp = ((p.get("width") or 0) * (p.get("height") or 0)) / 1_000_000
        score = mp + (p.get("size") or 0) / 20_000_000
        if p.get("date_taken"):
            score += 3
        if p.get("gps_lat") is not None:
            score += 1.5
        if any(h in name for h in _ORIGINAL_UNLIKELY_HINTS):
            score -= 4
        p["_score"] = score
        if best_score is None or score > best_score:
            best_i, best_score = i, score

    for i, p in enumerate(photos):
        p["keep"] = i == best_i
        p["facts"] = _photo_facts(p)

    kp = photos[best_i]
    kf = kp["facts"]
    others = [p for i, p in enumerate(photos) if i != best_i]

    # Keeper reason: name the attribute that actually separates it.
    if tier == "exact":
        kp["keep_reason"] = "Kept as the group's original — the others are byte-for-byte identical copies"
    else:
        reasons = []
        if kf["has_gps"] and not all(o["facts"]["has_gps"] for o in others):
            reasons.append("only copy with GPS location")
        if kf["has_date"] and not all(o["facts"]["has_date"] for o in others):
            reasons.append("has the original capture date")
        best_mp = max((o["facts"]["megapixels"] or 0) for o in others) if others else 0
        if (kf["megapixels"] or 0) > best_mp + 0.05:
            reasons.append(f"highest resolution ({kf['resolution']})")
        best_size = max((o.get("size") or 0) for o in others) if others else 0
        if (kp.get("size") or 0) > best_size:
            reasons.append(f"largest file ({kf['size_human']})")
        if not reasons:
            reasons.append("closest to an untouched original")
        kp["keep_reason"] = "Suggested keeper — " + "; ".join(reasons[:2])

    # Non-keeper notes.
    for p in others:
        f = p["facts"]
        if tier == "exact":
            p["dup_note"] = "identical file"
            continue
        note = None
        if any(h in (p.get("path") or "").lower() for h in _ORIGINAL_UNLIKELY_HINTS):
            note = "looks like a re-saved / edited copy"
        elif kf["has_gps"] and not f["has_gps"]:
            note = "no GPS location"
        elif kf["has_date"] and not f["has_date"]:
            note = "no capture date"
        elif (kf["megapixels"] or 0) > (f["megapixels"] or 0) + 0.05:
            note = f"lower resolution ({f['resolution']})"
        elif (kp.get("size") or 0) > (p.get("size") or 0):
            note = f"smaller file ({f['size_human']})"
        else:
            note = "near-identical to the keeper"
        p["dup_note"] = note

    for p in photos:
        p.pop("_score", None)


def _group_payload(rows: list[sqlite3.Row], idxs: list[int], tier: str) -> list[dict]:
    photos = []
    for i in idxs:
        photos.append({
            k: rows[i][k] for k in rows[i].keys()
            if k not in ("embedding", "phash", "capture_sig")
        })
    _pick_keeper(photos, tier)
    photos.sort(key=lambda p: (0 if p["keep"] else 1, p.get("date_taken") or "", p["photo_id"]))
    return photos


def count_pending_duplicate_signals(conn: sqlite3.Connection) -> int:
    return conn.execute(
        "SELECT COUNT(*) FROM photos WHERE status = 'indexed' "
        "AND (file_hash IS NULL OR phash IS NULL OR capture_sig IS NULL)"
    ).fetchone()[0]


def backfill_duplicate_signals(
    conn: sqlite3.Connection,
    *,
    limit: int | None = None,
    should_continue=None,
    on_progress=None,
) -> int:
    """Fill file_hash / phash / capture_sig for indexed rows that predate
    those columns. file_hash + capture_sig are read from the original file;
    phash from the saved thumbnail (fast, and identical to the worker's live
    path). Missing files are skipped. Commits every 200 rows so progress
    survives a mid-run stop. `should_continue()` (if given) is polled each
    row -- return False to abort cleanly. Returns rows updated.

    Runs on the DuplicateMaintenance background thread, not on the request
    path -- see app/indexing/dup_maintenance.py.
    """
    query = (
        "SELECT id, path, thumbnail_path FROM photos WHERE status = 'indexed' "
        "AND (file_hash IS NULL OR phash IS NULL OR capture_sig IS NULL)"
    )
    if limit:
        query += f" LIMIT {int(limit)}"

    rows = conn.execute(query).fetchall()
    updated = 0
    for n, row in enumerate(rows):
        if should_continue is not None and not should_continue():
            break

        file_hash = None
        phash_blob = None
        capture_sig = ""  # '' == computed, no EXIF signature (distinct from NULL == not yet computed)
        original = row["path"]
        try:
            if Path(original).is_file():
                file_hash = hashing.file_sha256(original)
                capture_sig = exif.extract(original)["capture_sig"] or ""
        except OSError:
            pass
        try:
            tp = row["thumbnail_path"]
            if tp and Path(tp).is_file():
                with Image.open(tp) as thumb:
                    phash_blob = hashing.phash_to_blob(hashing.perceptual_hash(thumb))
        except (OSError, ValueError):
            pass

        conn.execute(
            "UPDATE photos SET file_hash = COALESCE(?, file_hash), "
            "phash = COALESCE(?, phash), "
            "capture_sig = COALESCE(capture_sig, ?) WHERE id = ?",
            (file_hash, phash_blob, capture_sig, row["id"]),
        )
        updated += 1
        if updated % 200 == 0:
            conn.commit()
            if on_progress is not None:
                on_progress(n + 1, len(rows))

    conn.commit()
    if on_progress is not None:
        on_progress(len(rows), len(rows))
    return updated


_TIERS = ("exact", "near", "capture", "similar")


def find_duplicate_groups(
    conn: sqlite3.Connection,
    *,
    similarity_threshold: float = DUPLICATE_SIMILARITY_THRESHOLD,
    phash_max_distance: int = PHASH_MAX_DISTANCE,
) -> dict:
    """Four independent duplicate tiers, strongest first:

      exact    -- identical SHA-256 file_hash (byte-for-byte copies)
      near     -- pHash within `phash_max_distance` bits (same image,
                  re-encoded / resized / metadata-stripped)
      capture  -- identical EXIF capture_sig (same camera + precise timestamp
                  + exposure) AND pHash within CAPTURE_PHASH_MAX_DISTANCE:
                  the same shutter press rendered to different files
                  (RAW/JPEG, HEIC/JPEG, an EXIF-preserving edit). The pHash
                  check rejects different frames that merely share a
                  whole-second timestamp.
      similar  -- CLIP cosine >= threshold AND pHash close AND (when both are
                  known) capture times within seconds: burst frames / the
                  same scene, not just the same subject

    Byte-identical copies are collapsed to one representative in the weaker
    tiers (they're already actionable in `exact`), so the original shows up
    next to its variants without the exact-copy noise. A photo appears in
    exactly one tier; a cluster that collapses below 2 distinct files
    disappears from that tier.

    Returns {exact, near, capture, similar,
             stats:{groups, photos, reclaimable_bytes}}.
    """
    rows = conn.execute(
        """SELECT p.id AS photo_id, p.path, p.thumbnail_path, p.date_taken,
                  p.width, p.height, p.size, p.gps_lat, p.file_hash, p.phash,
                  p.capture_sig, e.embedding
           FROM photos p
           LEFT JOIN embeddings e ON e.photo_id = p.id
           WHERE p.status = 'indexed'"""
    ).fetchall()
    n = len(rows)
    empty = {t: [] for t in _TIERS}
    empty["stats"] = {"groups": 0, "photos": 0, "reclaimable_bytes": 0}
    if n < 2:
        return empty

    _phash_cache: dict[int, int | None] = {}

    def _ph(i: int) -> int | None:
        if i not in _phash_cache:
            blob = rows[i]["phash"]
            _phash_cache[i] = hashing.phash_from_blob(blob) if blob is not None else None
        return _phash_cache[i]

    def phash_close(i: int, j: int, max_dist: int) -> bool:
        a, b = _ph(i), _ph(j)
        if a is None or b is None:
            return False
        return hashing.hamming(a, b) <= max_dist

    def _epoch(i: int) -> float | None:
        ts = rows[i]["date_taken"]
        if not ts:
            return None
        try:
            return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None

    def same_moment(i: int, j: int) -> bool:
        ta, tb = _epoch(i), _epoch(j)
        if ta is None or tb is None:
            return True  # no timestamps to contradict the pixel/semantic match
        return abs(ta - tb) <= SIMILAR_TIME_GAP_SECONDS

    claimed: set[int] = set()

    def collapse_identical(idxs: list[int]) -> list[int]:
        """One representative per distinct file_hash; hash-less rows each kept."""
        out: list[int] = []
        seen: set[str] = set()
        for i in idxs:
            fh = rows[i]["file_hash"]
            if fh and fh in seen:
                continue
            if fh:
                seen.add(fh)
            out.append(i)
        return out

    def register(cluster: list[int], *, drop_claimed: bool = True) -> list[int] | None:
        """Collapse byte-identical copies to one representative; optionally
        drop members already shown in a stronger tier. Keep only if >=2
        distinct files remain, and claim the *whole* original cluster so
        weaker tiers don't re-surface any of it.

        `near` passes drop_claimed=False: an exact-dup group's members share a
        file_hash so they collapse to a single representative anyway, and we
        *want* that representative shown next to the resized/re-saved variant."""
        members = sorted(cluster)
        if drop_claimed:
            members = [i for i in members if i not in claimed]
        reps = collapse_identical(members)
        if len(reps) < 2:
            return None
        claimed.update(cluster)
        return reps

    # ---- exact: file_hash equality --------------------------------------
    by_hash: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        if r["file_hash"]:
            by_hash.setdefault(r["file_hash"], []).append(i)
    exact_groups = [sorted(g) for g in by_hash.values() if len(g) >= 2]
    for g in exact_groups:
        claimed.update(g)

    # ---- near: pHash Hamming distance via BK-tree ----------------------
    tree = BKTree()
    for i in range(n):
        if rows[i]["phash"] is not None:
            tree.add(hashing.phash_from_blob(rows[i]["phash"]), i)
    near_pairs: list[tuple[int, int]] = []
    if phash_max_distance >= 0:
        for i in range(n):
            if rows[i]["phash"] is None:
                continue
            h = hashing.phash_from_blob(rows[i]["phash"])
            for j, _dist in tree.query(h, phash_max_distance):
                if j > i:
                    near_pairs.append((i, j))
    near_groups = [
        g for g in (register(c, drop_claimed=False)
                    for c in _clusters_from_pairs(n, near_pairs)) if g
    ]

    # ---- capture: identical EXIF shutter-actuation signature ----------
    # Corroborated by pHash: same signature + near-identical pixels == the
    # same shot rendered twice. Same signature + different pixels == two
    # different frames the camera stamped with the same whole-second time.
    by_sig: dict[str, list[int]] = {}
    for i, r in enumerate(rows):
        if r["capture_sig"]:  # '' and NULL both mean "no signature"
            by_sig.setdefault(r["capture_sig"], []).append(i)
    capture_pairs: list[tuple[int, int]] = []
    for members in by_sig.values():
        if len(members) < 2:
            continue
        for a_pos in range(len(members)):
            for b_pos in range(a_pos + 1, len(members)):
                i, j = members[a_pos], members[b_pos]
                if phash_close(i, j, CAPTURE_PHASH_MAX_DISTANCE):
                    capture_pairs.append((i, j))
    capture_groups = [g for g in (register(sorted(c)) for c in _clusters_from_pairs(n, capture_pairs)) if g]

    # ---- similar: CLIP cosine ---------------------------------------
    emb_idx = [i for i in range(n) if rows[i]["embedding"] is not None]
    similar_groups: list[list[int]] = []
    if len(emb_idx) >= 2:
        vecs = np.stack([np.frombuffer(rows[i]["embedding"], dtype=np.float32) for i in emb_idx])
        sim_pairs: list[tuple[int, int]] = []
        CHUNK = 512
        m = len(emb_idx)
        for start in range(0, m, CHUNK):
            end = min(start + CHUNK, m)
            sims = vecs[start:end] @ vecs.T
            for local_i in range(end - start):
                i = start + local_i
                for j in np.where(sims[local_i, i + 1:] >= similarity_threshold)[0] + (i + 1):
                    a, b = emb_idx[i], emb_idx[int(j)]
                    # CLIP near-identity alone flags different photos of the
                    # same subject -- require matching pixel layout and, when
                    # known, that they were taken moments apart.
                    if phash_close(a, b, SIMILAR_PHASH_MAX_DISTANCE) and same_moment(a, b):
                        sim_pairs.append((a, b))
        similar_groups = [g for g in (register(c) for c in _clusters_from_pairs(n, sim_pairs)) if g]

    def build(groups: list[list[int]], tier: str) -> list[list[dict]]:
        out = [_group_payload(rows, g, tier) for g in groups]
        out.sort(key=lambda grp: -len(grp))
        return out

    result = {
        "exact": build(exact_groups, "exact"),
        "near": build(near_groups, "near"),
        "capture": build(capture_groups, "capture"),
        "similar": build(similar_groups, "similar"),
    }

    reclaimable = 0
    total_photos = 0
    for tier in _TIERS:
        for grp in result[tier]:
            total_photos += len(grp)
            reclaimable += sum((p.get("size") or 0) for p in grp if not p.get("keep"))

    result["stats"] = {
        "groups": sum(len(result[t]) for t in _TIERS),
        "photos": total_photos,
        "reclaimable_bytes": reclaimable,
    }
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
    status = dict(row)

    # Throughput + ETA from the last 3 minutes of `indexed_at` timestamps, so
    # the progress bar can show "~2h 40m left" instead of a bare fraction.
    status["rate_per_min"] = None
    status["eta_seconds"] = None
    if status.get("pending"):
        rec = conn.execute(
            """SELECT COUNT(*) AS n,
                      MIN(indexed_at) AS first_at, MAX(indexed_at) AS last_at
               FROM photos
               WHERE status = 'indexed' AND indexed_at IS NOT NULL
                 AND datetime(indexed_at) >= datetime('now', '-3 minutes')"""
        ).fetchone()
        if rec and rec["n"] and rec["first_at"] and rec["last_at"] and rec["first_at"] != rec["last_at"]:
            span = (_parse_iso(rec["last_at"]) - _parse_iso(rec["first_at"])).total_seconds()
            if span > 0:
                rate = rec["n"] / span  # photos/sec
                status["rate_per_min"] = round(rate * 60, 1)
                status["eta_seconds"] = int(status["pending"] / rate) if rate > 0 else None
    return status


def _parse_iso(ts: str):
    return datetime.fromisoformat(str(ts).replace("Z", "+00:00").replace(" ", "T"))
