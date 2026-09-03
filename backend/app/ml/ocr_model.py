from __future__ import annotations

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR

# Minimum OCR text regions for a photo to be *eligible* to be a document.
# This is only a floor -- worker._process_one also requires the CLIP document
# classifier to agree (see app/ml/doc_classifier.py), which is what actually
# rejects camera-LCD close-ups, signboards and watermarked photos. Region
# count alone (the old >=6 rule) misfired on all of those.
DOCUMENT_MIN_REGIONS = 4

# OCR runs on the full-resolution decode. A 6000x8000 phone photo is far
# larger than the recognition models need for printed/screen text and just
# slows the indexing thread (which stalls the progress bar). Cap the long
# edge -- 2200px keeps small screenshot text legible while roughly halving
# OCR time on large images.
_OCR_MAX_EDGE = 2200

# Deskew is only applied when the estimate looks trustworthy: enough
# text-like pixels, and an angle that's a plausible "photographed at a
# slight tilt" rather than a 90-degree misread or a landscape photo with a
# stray sign.
_DESKEW_MIN_DEG = 0.8   # below this a rotation isn't worth the resample
_DESKEW_MAX_DEG = 12.0
_DESKEW_MIN_INK_FRACTION = 0.012


def _estimate_skew_deg(gray: np.ndarray) -> float | None:
    """Correction angle in degrees for tilted text (feed straight into
    getRotationMatrix2D), or None when the image doesn't look like a tilted
    document. Projection-profile method: the true rotation is the one whose
    horizontal ink projection has the sharpest row-to-row transitions, i.e.
    the one that lines the text rows up with the pixel grid. Robust across
    OpenCV versions and naturally returns ~0 for non-document photos."""
    _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)
    if int(np.count_nonzero(mask)) < _DESKEW_MIN_INK_FRACTION * mask.size:
        return None

    h, w = mask.shape
    s = 900 / max(h, w)
    small = cv2.resize(mask, (max(1, round(w * s)), max(1, round(h * s)))) if s < 1 else mask
    ch, cw = small.shape[0] / 2, small.shape[1] / 2

    def sharpness(angle: float) -> float:
        m = cv2.getRotationMatrix2D((cw, ch), angle, 1.0)
        rot = cv2.warpAffine(small, m, (small.shape[1], small.shape[0]))
        proj = rot.sum(axis=1, dtype=np.float64)
        return float(np.var(np.diff(proj)))

    angles = np.arange(-_DESKEW_MAX_DEG, _DESKEW_MAX_DEG + 0.25, 0.5)
    scores = np.array([sharpness(a) for a in angles])
    best = float(angles[int(np.argmax(scores))])
    # A confident tilt beats the no-rotation baseline by a clear margin.
    if scores.max() < sharpness(0.0) * 1.15:
        return None
    if abs(best) < _DESKEW_MIN_DEG or abs(best) > _DESKEW_MAX_DEG:
        return None
    return best


def preprocess_for_ocr(bgr: np.ndarray) -> np.ndarray:
    """Downscale-cap + contrast-normalize + deskew before OCR. Safe on
    ordinary photos: contrast normalization is mild and deskew only fires
    when the tilt estimate is confident and small."""
    h, w = bgr.shape[:2]

    scale = _OCR_MAX_EDGE / max(h, w)
    if scale < 1.0:
        bgr = cv2.resize(bgr, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)

    # CLAHE on the luminance channel lifts faint receipt / whiteboard text
    # without blowing out normal photos.
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    l = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(l)
    bgr = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    skew = _estimate_skew_deg(gray)
    if skew is not None:
        gh, gw = bgr.shape[:2]
        m = cv2.getRotationMatrix2D((gw / 2, gh / 2), skew, 1.0)
        bgr = cv2.warpAffine(bgr, m, (gw, gh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)

    return bgr


class OcrEngine:
    """Wraps RapidOCR (PP-OCR detection + recognition, ONNX Runtime-backed,
    no PyTorch/PaddlePaddle at runtime).

    Runs on the sidecar's indexing thread inside `worker._process_one`, one
    photo at a time -- it never touches the Electron main process or the
    FastAPI request loop, so it can't freeze the UI. It does compete for CPU
    with an in-progress search; that's expected and bounded by the batch
    pipeline.

    The default models cover Latin + Chinese scripts. Other scripts (Telugu,
    Devanagari, Arabic, ...) need a swapped recognition model + char dict --
    a bundling/size decision, tracked separately.
    """

    def __init__(self):
        self._ocr = None

    def load(self) -> None:
        # text_score: drop very-low-confidence recognitions (noise on busy
        # photos). Leave detection params at RapidOCR defaults -- they're
        # tuned for the natural-image case, which is most of a photo library.
        self._ocr = RapidOCR(text_score=0.5)

    def extract_text(self, bgr_image: np.ndarray) -> tuple[str, int]:
        """Returns (concatenated_text, region_count)."""
        assert self._ocr is not None, "call load() first"
        prepped = preprocess_for_ocr(bgr_image)
        result, _ = self._ocr(prepped)
        if not result:
            return "", 0
        return " ".join(line[1] for line in result), len(result)
