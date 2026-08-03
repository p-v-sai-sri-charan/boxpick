"""M1 CLI proof of concept: python index.py <folder> [<folder> ...]

Walks the given folder(s), extracts EXIF + thumbnails, computes CLIP image
embeddings via ONNX Runtime, and stores everything in the local SQLite+
sqlite-vec index. Safe to re-run: unchanged files are skipped, changed/new
files are (re)processed, and deleted files are soft-deleted.
"""
from __future__ import annotations

import argparse
import time

from app.db import repository as repo
from app.indexing.worker import run_indexing, scan_folder
from app.ml.clip_model import ClipEngine


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folders", nargs="+", help="Folder(s) to scan and index")
    args = parser.parse_args()

    conn = repo.connect()

    for folder in args.folders:
        print(f"Scanning {folder} ...")
        count = scan_folder(conn, folder)
        print(f"  found {count} image files")

    status = repo.job_status(conn)
    print(f"Queue: {status}")

    print("Loading CLIP ONNX model ...")
    engine = ClipEngine()
    engine.load()
    print(f"Using execution provider: {engine.active_provider}")

    start = time.time()

    def progress(status):
        print(f"  progress: {status}")

    run_indexing(conn, engine, on_progress=progress)
    elapsed = time.time() - start
    final = repo.job_status(conn)
    print(f"Done in {elapsed:.1f}s. Final status: {final}")


if __name__ == "__main__":
    main()
