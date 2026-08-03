from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator

from app.config import IMAGE_EXTENSIONS


def walk_images(root: str | Path) -> Iterator[tuple[str, int, float]]:
    """Recursively yield (path, size, mtime) for every image file under root."""
    root = str(root)
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(entry.path)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
            except OSError:
                continue
            ext = os.path.splitext(entry.name)[1].lower()
            if ext not in IMAGE_EXTENSIONS:
                continue
            try:
                stat = entry.stat()
            except OSError:
                continue
            yield entry.path, stat.st_size, stat.st_mtime
