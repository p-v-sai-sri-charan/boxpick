from __future__ import annotations

import threading

from app.db import repository as repo
from app.indexing.worker import run_indexing, scan_folder
from app.ml.clip_model import ClipEngine
from app.ml.doc_classifier import DocClassifier
from app.ml.face_model import FaceEngine
from app.ml.mood_model import MoodClassifier
from app.ml.ocr_model import OcrEngine


class IndexingManager:
    """Owns the single background indexing thread. Only one indexing run is
    ever active at a time; a second start() call while one is running is a
    no-op that returns False, matching the plan's single-writer worker design
    (WAL mode lets concurrent HTTP reads proceed while this thread writes)."""

    def __init__(self, engine: ClipEngine, face_engine: FaceEngine, ocr_engine: OcrEngine,
                 mood_classifier: MoodClassifier, doc_classifier: DocClassifier):
        self._engine = engine
        self._face_engine = face_engine
        self._ocr_engine = ocr_engine
        self._mood_classifier = mood_classifier
        self._doc_classifier = doc_classifier
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._running_event = threading.Event()
        self._running_event.set()  # not paused by default
        self._paused = False

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def paused(self) -> bool:
        return self._paused

    def pause(self) -> None:
        self._paused = True
        self._running_event.clear()

    def resume(self) -> None:
        self._paused = False
        self._running_event.set()

    def start(self, folders: list[str]) -> bool:
        """Register + scan the given folders (enqueuing their new/changed
        photos as `pending`), then ensure the background worker is running.

        Safe to call while an indexing run is already in progress: the new
        folders are scanned on a short-lived connection and the running
        worker picks up the freshly-pending rows on its next batch poll
        (`run_indexing` loops until `pending_photos` is empty). Returns True
        if a worker is now running for this work, False only if the scan
        itself failed.
        """
        with self._lock:
            scan_conn = repo.connect()
            try:
                for folder in folders:
                    scan_folder(scan_conn, folder)
            finally:
                scan_conn.close()

            if self.running:
                # Existing run will consume the new pending rows.
                return True

            self._paused = False
            self._running_event.set()

            conn = repo.connect()

            def _run() -> None:
                try:
                    run_indexing(
                        conn,
                        self._engine,
                        self._face_engine,
                        self._ocr_engine,
                        self._mood_classifier,
                        self._doc_classifier,
                        running_event=self._running_event,
                    )
                finally:
                    conn.close()

            self._thread = threading.Thread(target=_run, daemon=True)
            self._thread.start()
            return True
