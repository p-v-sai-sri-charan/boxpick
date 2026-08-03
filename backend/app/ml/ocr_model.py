from __future__ import annotations

import numpy as np
from rapidocr_onnxruntime import RapidOCR

# A "document" (screenshot, scan, receipt, chat conversation...) has many
# distinct detected text regions/lines. A stray camera watermark (date/time
# stamp, institution name burned into the corner of an ordinary photo) is
# typically only 2-3 regions and would otherwise cross a raw-character-count
# threshold easily -- measured on real data: a crowd photo with just a
# timestamp watermark produced 3 regions / 23 chars, while an actual
# screenshot produced 42 regions / 825 chars. Region count separates these
# cleanly where character count alone doesn't.
DOCUMENT_MIN_REGIONS = 6


class OcrEngine:
    """Wraps RapidOCR (PP-OCR detection + recognition, ONNX Runtime-backed,
    no PyTorch/PaddlePaddle at runtime)."""

    def __init__(self):
        self._ocr = None

    def load(self) -> None:
        self._ocr = RapidOCR()

    def extract_text(self, bgr_image: np.ndarray) -> tuple[str, int]:
        """Returns (concatenated_text, region_count)."""
        assert self._ocr is not None, "call load() first"
        result, _ = self._ocr(bgr_image)
        if not result:
            return "", 0
        return " ".join(line[1] for line in result), len(result)


def is_document(region_count: int) -> bool:
    return region_count >= DOCUMENT_MIN_REGIONS
