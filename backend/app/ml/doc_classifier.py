from __future__ import annotations

import numpy as np

from app.ml.clip_model import ClipEngine

# Zero-shot document typing off the CLIP image embedding already computed for
# every photo (same trick as MoodClassifier). Two jobs:
#
#   1. Gate. Some prompts are deliberately "this is a photograph, not a
#      document" -- a picture of a camera LCD, a landscape with a signboard,
#      an ordinary photo of people. If one of those wins, the photo is NOT a
#      document no matter how much text OCR found in it.
#   2. Sub-type. For real documents, which kind.
#
# Keys starting with "_" are the "not a document" bucket.
_PROMPTS: dict[str, str] = {
    "id_card": "a photo or scan of an identity card, passport, driver's license, or PAN card",
    "receipt": "a photo or scan of a receipt, bill, or invoice",
    "screenshot": "a screenshot of a phone or computer screen or app",
    "note": "a photo of a whiteboard, handwritten notes, or a page of handwriting",
    "form": "a scan of a printed form, letter, contract, or page of text",
    "_photo_people": "an ordinary photograph of a person or group of people",
    "_photo_scene": "an ordinary photograph of a landscape, building, or objects",
    "_photo_device": "a photograph of a camera, phone, or other electronic device",
    "_photo_sign": "an outdoor photograph that happens to contain a sign or billboard",
}

DOC_TYPES = tuple(k for k in _PROMPTS if not k.startswith("_"))


class DocClassifier:
    def __init__(self, engine: ClipEngine):
        self._engine = engine
        self._keys: list[str] = list(_PROMPTS)
        self._prompt_embeddings: np.ndarray | None = None

    def load(self) -> None:
        # batch size 1 -- the exported CLIP text encoder only handles that
        # reliably (see MoodClassifier for the full story).
        self._prompt_embeddings = np.stack(
            [self._engine.embed_text([_PROMPTS[k]])[0] for k in self._keys]
        )

    def classify(self, image_embedding) -> tuple[bool, str | None]:
        """Returns (is_document, doc_type). doc_type is None when not a
        document."""
        assert self._prompt_embeddings is not None, "call load() first"
        sims = self._prompt_embeddings @ np.asarray(image_embedding)
        best = self._keys[int(np.argmax(sims))]
        if best.startswith("_"):
            return False, None
        return True, best
