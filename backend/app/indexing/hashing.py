from __future__ import annotations

import hashlib
import struct

import numpy as np
from PIL import Image
from scipy.fft import dct

# ---------------------------------------------------------------------------
# Two independent duplicate signals, computed once during indexing:
#
#   file_sha256  -- SHA-256 of the raw file bytes. Groups byte-for-byte
#                   identical files (same photo copied into two folders).
#                   Zero false positives; misses anything re-encoded/resized.
#
#   perceptual_hash -- 64-bit DCT ("pHash") over a 32x32 grayscale reduction.
#                   Groups the *same image* after resize / re-compression /
#                   EXIF stripping / minor brightness shifts. Compared by
#                   Hamming distance, not equality. Not robust to rotation or
#                   large crops -- that's what the CLIP-embedding "similar"
#                   tier is for.
#
# pHash is always taken from the already-decoded thumbnail (see worker
# `_process_one` and `repository.backfill_duplicate_hashes`) so the live and
# backfill paths produce identical hashes for the same photo.
# ---------------------------------------------------------------------------

_PHASH_REDUCE = 32
_PHASH_LOWFREQ = 8  # -> 8*8 = 64 bits


def file_sha256(path: str, *, chunk_size: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def perceptual_hash(img: Image.Image) -> int:
    """64-bit DCT perceptual hash. Deterministic for a given pixel input."""
    gray = img.convert("L").resize(
        (_PHASH_REDUCE, _PHASH_REDUCE), Image.LANCZOS
    )
    pixels = np.asarray(gray, dtype=np.float32)
    coeffs = dct(dct(pixels, axis=0, norm="ortho"), axis=1, norm="ortho")
    low = coeffs[:_PHASH_LOWFREQ, :_PHASH_LOWFREQ].flatten()
    # Exclude the DC term (index 0) from the threshold so a flat brightness
    # change doesn't flip a large share of the bits.
    median = float(np.median(low[1:]))
    bits = low > median
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return value  # always fits in 64 bits


def phash_to_blob(value: int) -> bytes:
    """8-byte big-endian. Stored as BLOB rather than INTEGER because a full
    64-bit unsigned hash overflows SQLite's signed INTEGER range."""
    return struct.pack(">Q", value & 0xFFFFFFFFFFFFFFFF)


def phash_from_blob(blob: bytes) -> int:
    return struct.unpack(">Q", blob)[0]


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()
