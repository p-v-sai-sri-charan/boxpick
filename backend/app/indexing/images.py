from __future__ import annotations

import numpy as np
from PIL import Image
import pillow_heif

from app.config import CLIP_IMAGE_SIZE, THUMBNAIL_SIZE

pillow_heif.register_heif_opener()

_CLIP_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
_CLIP_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)


def load_rgb(path: str) -> Image.Image:
    img = Image.open(path)
    img = img.convert("RGB")
    return img


def to_bgr(img: Image.Image) -> np.ndarray:
    """Reuses the already-decoded PIL image for face detection instead of a
    second file read/decode -- OpenCV expects BGR channel order."""
    return np.asarray(img)[:, :, ::-1]


def make_thumbnail(img: Image.Image, size: int = THUMBNAIL_SIZE) -> Image.Image:
    thumb = img.copy()
    thumb.thumbnail((size, size), Image.LANCZOS)
    return thumb


def clip_preprocess(img: Image.Image, size: int = CLIP_IMAGE_SIZE) -> np.ndarray:
    """Resize shortest side to `size`, center-crop to size x size, normalize.
    Returns a (3, size, size) float32 array matching CLIP's expected input."""
    w, h = img.size
    scale = size / min(w, h)
    new_w, new_h = round(w * scale), round(h * scale)
    resized = img.resize((new_w, new_h), Image.BICUBIC)

    left = (new_w - size) // 2
    top = (new_h - size) // 2
    cropped = resized.crop((left, top, left + size, top + size))

    arr = np.asarray(cropped, dtype=np.float32) / 255.0
    arr = (arr - _CLIP_MEAN) / _CLIP_STD
    return arr.transpose(2, 0, 1)  # HWC -> CHW
