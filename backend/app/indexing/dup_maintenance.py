from __future__ import annotations

import logging
import threading

from app.db import repository as repo

log = logging.getLogger(__name__)


class DuplicateMaintenance:
    """Owns a single daemon thread that fills file_hash / phash / capture_sig
    for photos indexed before those columns existed.

    Kicked off at sidecar startup (`create_app`) and re-checked whenever the
    Duplicates view is opened (`GET /duplicates`). New photos get their
    signals inline in `worker._process_one`, so once the first post-upgrade
    sweep finishes this stays a no-op.

    Deliberately separate from IndexingManager: this work needs no ML models,
    must never block a `/duplicates` request, and running it alongside an
    active index pass is fine (WAL mode; both are single-writer-at-a-time and
    this one yields via `should_continue`)."""

    def __init__(self) -> None:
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
        """Start a sweep if one isn't already going. Returns True if it
        started one."""
        with self._lock:
            if self.running:
                return False
            self._stop.clear()

            conn = repo.connect()
            self._total = repo.count_pending_duplicate_signals(conn)
            self._done = 0
            if self._total == 0:
                conn.close()
                return False

            def _run() -> None:
                try:
                    def progress(done: int, total: int) -> None:
                        self._done, self._total = done, total

                    repo.backfill_duplicate_signals(
                        conn,
                        should_continue=lambda: not self._stop.is_set(),
                        on_progress=progress,
                    )
                except Exception:
                    log.exception("duplicate-signal backfill failed")
                finally:
                    conn.close()

            self._thread = threading.Thread(
                target=_run, name="dup-maintenance", daemon=True
            )
            self._thread.start()
            return True
