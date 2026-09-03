from __future__ import annotations

import sqlite3
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from app.config import INDEX_BATCH_SIZE, THUMBNAILS_DIR, ensure_app_dirs
from app.db import repository as repo
from app.indexing import exif, geocode, hashing, images, scanner
from app.ml.clip_model import ClipEngine
from app.ml.doc_classifier import DocClassifier
from app.ml.face_model import FaceEngine
from app.ml.mood_model import MoodClassifier
from app.ml.ocr_model import OcrEngine

# The CLIP document classifier does the real work now; this is just a floor to
# stop a photo with one or two stray words (a jersey number, a shopfront) from
# being typed as a document on the classifier's say-so alone.
_MIN_DOC_REGIONS = 4


def scan_folder(conn: sqlite3.Connection, root: str) -> int:
    """Walk `root`, upsert pending rows for new/changed files, soft-delete
    rows for files no longer present. Returns count of files seen."""
    repo.add_scan_folder(conn, root)
    conn.commit()
    seen: set[str] = set()
    count = 0
    for path, size, mtime in scanner.walk_images(root):
        repo.upsert_pending_photo(conn, path, size, mtime)
        seen.add(path)
        count += 1
    conn.commit()
    repo.mark_missing_as_deleted(conn, seen, root)
    conn.commit()
    return count


def _process_faces(conn: sqlite3.Connection, face_engine: FaceEngine, photo_id: int, bgr: np.ndarray) -> None:
    """Detects faces in `bgr`, matches each against existing people (or
    creates a new person), and records the photo<->person links. Re-clears
    any faces from a previous pass first so re-indexing a changed photo
    doesn't accumulate duplicate detections."""
    repo.clear_faces_for_photo(conn, photo_id)

    for face in face_engine.detect_faces(bgr):
        person_id = repo.match_person(conn, face.embedding)
        if person_id is None:
            person_id = repo.create_person(conn, face.embedding)
            thumb_path = THUMBNAILS_DIR / f"face_{person_id}.jpg"
            cv2.imwrite(str(thumb_path), face.aligned_crop)
            repo.set_person_thumbnail(conn, person_id, str(thumb_path))
        repo.add_face(conn, photo_id, person_id, face.score, face.embedding)


def _process_one(
    engine: ClipEngine,
    face_engine: FaceEngine,
    ocr_engine: OcrEngine,
    mood_classifier: MoodClassifier,
    doc_classifier: DocClassifier,
    conn: sqlite3.Connection,
    photo_id: int,
    path: str,
) -> dict:
    img = images.load_rgb(path)
    thumb = images.make_thumbnail(img)
    tensor = images.clip_preprocess(img)
    bgr = images.to_bgr(img)

    # Duplicate-detection signals. pHash is taken from `thumb` (not the
    # full-res image) so it matches what `repository.backfill_duplicate_hashes`
    # computes from the saved thumbnail for pre-existing rows.
    file_hash = hashing.file_sha256(path)
    phash = hashing.perceptual_hash(thumb)

    # Keyed by the stable DB id (not Python's hash(), which is randomized
    # per-process) so re-processing the same photo overwrites its old
    # thumbnail instead of leaking a new file under a new name each run.
    thumb_path = THUMBNAILS_DIR / f"{photo_id}.jpg"
    thumb.save(thumb_path, "JPEG", quality=85)

    meta = exif.extract(path)
    embedding = engine.embed_images(tensor[np.newaxis, ...])[0]

    place = None
    if meta["gps_lat"] is not None and meta["gps_lon"] is not None:
        place = geocode.place_name(meta["gps_lat"], meta["gps_lon"])

    _process_faces(conn, face_engine, photo_id, bgr)

    ocr_text, ocr_region_count = ocr_engine.extract_text(bgr)

    # "Has text" isn't "is a document": a camera-LCD close-up, a landscape
    # with a signboard, a group photo with a watermark all trip a raw region
    # count. Require the CLIP classifier to also call it a document -- and it
    # supplies the sub-type (id_card / receipt / screenshot / note / form).
    clip_is_doc, doc_type = doc_classifier.classify(embedding)
    doc = clip_is_doc and ocr_region_count >= _MIN_DOC_REGIONS
    if not doc:
        doc_type = None

    # A document has no meaningful "mood" -- skip the classification entirely
    # so scans/receipts/screenshots don't pollute the Moods view.
    mood = None if doc else mood_classifier.classify(embedding)

    return {
        "width": img.width,
        "height": img.height,
        "date_taken": meta["date_taken"],
        "gps_lat": meta["gps_lat"],
        "gps_lon": meta["gps_lon"],
        "place_name": place,
        "thumbnail_path": str(thumb_path),
        "embedding": embedding.tolist(),
        "ocr_text": ocr_text,
        "is_document": doc,
        "ocr_region_count": ocr_region_count,
        "doc_type": doc_type,
        "mood": mood,
        "file_hash": file_hash,
        "phash": phash,
        "capture_sig": meta["capture_sig"],
    }


def run_indexing(
    conn: sqlite3.Connection,
    engine: ClipEngine,
    face_engine: FaceEngine,
    ocr_engine: OcrEngine,
    mood_classifier: MoodClassifier,
    doc_classifier: DocClassifier,
    on_progress=None,
    running_event=None,
) -> None:
    """running_event: a threading.Event that's SET while indexing is allowed
    to run and CLEARED while paused. wait()-ing on it blocks precisely while
    paused and returns immediately otherwise. Checked once per batch, so
    pause takes effect within one batch (<= INDEX_BATCH_SIZE photos)."""
    ensure_app_dirs()
    while True:
        if running_event is not None:
            running_event.wait()
        batch = repo.pending_photos(conn, INDEX_BATCH_SIZE)
        if not batch:
            # Grace re-poll: a folder added via IndexingManager.start() right
            # as the queue drained enqueues new pending rows on another
            # connection. Give that commit a moment to land before deciding
            # the run is finished, so newly-added folders aren't stranded
            # until the next start() call.
            time.sleep(0.5)
            batch = repo.pending_photos(conn, INDEX_BATCH_SIZE)
            if not batch:
                break
        for row in batch:
            try:
                result = _process_one(engine, face_engine, ocr_engine, mood_classifier, doc_classifier, conn, row["id"], row["path"])
                repo.mark_indexed(conn, row["id"], **result)
            except Exception as e:
                repo.mark_error(conn, row["id"], str(e))
                print(f"[worker] error indexing {row['path']}: {e}", file=sys.stderr)
        conn.commit()
        if on_progress:
            on_progress(repo.job_status(conn))
