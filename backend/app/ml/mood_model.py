from __future__ import annotations

import numpy as np

from app.ml.clip_model import ClipEngine

# Zero-shot classification against a fixed prompt set using CLIP's own text
# encoder -- no separate model/training needed. Every photo's CLIP image
# embedding is already computed during indexing for semantic search, so
# mood classification here is just an 8x512 dot product per photo.
MOOD_LABELS = ["happy", "sad", "calm", "exciting", "romantic", "tense", "festive", "neutral"]
_MOOD_PROMPTS = [f"a {label} photo" for label in MOOD_LABELS]


class MoodClassifier:
    def __init__(self, engine: ClipEngine):
        self._engine = engine
        self._prompt_embeddings: np.ndarray | None = None

    def load(self) -> None:
        # One at a time, not a single batched call: the exported CLIP text
        # encoder ONNX graph only reliably handles batch size 1 (a latent
        # export artifact -- every prior caller only ever embedded one query
        # string, so batch>1 never got exercised until this multi-prompt
        # classifier). Fine here since this only runs once at startup.
        self._prompt_embeddings = np.stack([self._engine.embed_text([p])[0] for p in _MOOD_PROMPTS])

    def classify(self, image_embedding: np.ndarray) -> str:
        assert self._prompt_embeddings is not None, "call load() first"
        similarities = self._prompt_embeddings @ np.asarray(image_embedding)
        return MOOD_LABELS[int(np.argmax(similarities))]
