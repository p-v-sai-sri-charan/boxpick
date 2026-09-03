from __future__ import annotations

import logging
import threading

from app.db import repository as repo

log = logging.getLogger(__name__)


class ReclassifyMaintenance:
    """One daemon-thread pass that re-derives is_document / doc_type / mood for
    photos indexed before the CLIP document gate existed (ocr_region_count IS
    NULL). Embedding-only -- no image decode, no OCR -- so it's cheap and never
    touches the request path. Started once in `create_app`; a no-op after the
    first sweep completes."""

    def __init__(self, doc_classifier, mood_classifier) -> None:
        self._doc = doc_classifier
        self._mood = mood_classifier
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._total = 0
        self._done = 0

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def status(self) -> dict:
        return {"running": self.running, "total": self._total, "done": self._done}

    def stop(self) -> None:
        self._stop.set()

    def ensure_running(self) -> bool:
        with self._lock:
            if self.running:
                return False
            self._stop.clear()
            conn = repo.connect()
            self._total = conn.execute(
                "SELECT COUNT(*) FROM photos WHERE status = 'indexed' AND ocr_region_count IS NULL"
            ).fetchone()[0]
            self._done = 0
            if self._total == 0:
                conn.close()
                return False

            def _run() -> None:
                try:
                    def progress(done: int, total: int) -> None:
                        self._done, self._total = done, total

                    repo.reclassify_documents(
                        conn, self._doc, self._mood,
                        should_continue=lambda: not self._stop.is_set(),
                        on_progress=progress,
                    )
                except Exception:
                    log.exception("document reclassify pass failed")
                finally:
                    conn.close()

            self._thread = threading.Thread(target=_run, name="reclassify", daemon=True)
            self._thread.start()
            return True
