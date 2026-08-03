from __future__ import annotations

import platform
import sys

import numpy as np
import onnxruntime as ort

from app.config import MODELS_DIR
from app.ml.tokenizer import ClipTokenizer

_GPU_PROVIDER_PRIORITY = {
    "Windows": ["DmlExecutionProvider", "CUDAExecutionProvider", "CPUExecutionProvider"],
    "Darwin": ["CoreMLExecutionProvider", "CPUExecutionProvider"],
}


def _select_providers(mode: str) -> list[str]:
    """mode: 'cpu' forces CPU only. 'auto'/'gpu' both try the platform's
    GPU-capable providers first with a CPU fallback -- they resolve to the
    same underlying provider list; the difference is purely in what the UI
    tells the user (see ClipEngine.load: 'gpu' compares the requested mode
    against what actually loaded, so a silent GPU->CPU fallback is visible
    instead of just quietly working like 'auto' treats it)."""
    if mode == "cpu":
        return ["CPUExecutionProvider"]
    wanted = _GPU_PROVIDER_PRIORITY.get(platform.system(), ["CPUExecutionProvider"])
    available = set(ort.get_available_providers())
    return [p for p in wanted if p in available] or ["CPUExecutionProvider"]


class ClipEngine:
    """Loads the ONNX image/text encoders and exposes embedding methods.
    Provider selection tries GPU-capable providers first, per-provider, and
    logs+exposes whichever one actually initialized. load() can be called
    again at runtime (e.g. after the user changes the CPU/GPU preference) to
    recreate the sessions with a new provider list -- no full app restart
    needed.

    Image and text encoders are tracked (and can fall back) independently:
    some GPU execution providers can successfully *create* a session for one
    model and then fail only at actual inference time on a specific op
    pattern in the other (observed with the image encoder's ViT reshape ops
    on DirectML -- see _run_with_fallback). Session creation succeeding is
    not sufficient proof a provider actually works for a given model.
    """

    def __init__(self, models_dir=MODELS_DIR):
        self.models_dir = models_dir
        self._image_session: ort.InferenceSession | None = None
        self._text_session: ort.InferenceSession | None = None
        self._image_path = None
        self._text_path = None
        self.image_provider = "uninitialized"
        self.text_provider = "uninitialized"
        self.requested_mode = "auto"
        self._tokenizer = ClipTokenizer()

    def _make_session(self, path, mode: str) -> tuple[ort.InferenceSession, str]:
        providers = _select_providers(mode)
        last_err = None
        for provider in providers:
            try:
                session = ort.InferenceSession(str(path), providers=[provider])
                return session, provider
            except Exception as e:  # provider init can fail per-provider
                last_err = e
                continue
        raise RuntimeError(f"No ONNX Runtime provider could load {path}: {last_err}")

    def load(self, mode: str = "auto") -> None:
        self.requested_mode = mode
        self._image_path = self.models_dir / "clip_image_encoder.onnx"
        self._text_path = self.models_dir / "clip_text_encoder.onnx"
        self._image_session, self.image_provider = self._make_session(self._image_path, mode)
        self._text_session, self.text_provider = self._make_session(self._text_path, mode)
        print(
            f"[clip_model] mode={mode} image encoder provider={self.image_provider} "
            f"text encoder provider={self.text_provider}",
            file=sys.stderr,
        )

    @property
    def active_provider(self) -> str:
        """Kept for /system/info backward compatibility. The image encoder
        is the throughput-critical one (every indexed photo runs through it,
        vs. one text embed per search), so it's the representative value;
        image_provider/text_provider expose the full picture when they
        differ (see gpu_fallback and the mixed-fallback case it covers)."""
        return self.image_provider

    @property
    def gpu_fallback(self) -> bool:
        """True if the user asked for GPU but either encoder ended up on
        CPU anyway -- surfaced in /system/info so the UI can show a warning
        instead of leaving it a silent mystery."""
        return self.requested_mode == "gpu" and (
            self.image_provider == "CPUExecutionProvider" or self.text_provider == "CPUExecutionProvider"
        )

    def _run_with_fallback(self, which: str, run_fn):
        """Some ops only fail once real data actually flows through a given
        execution provider's kernel, not at session-creation time (this is
        exactly what happened with the image encoder on DirectML: the
        session created successfully, then the first real .run() call
        crashed on a Reshape kernel). Catching only session creation isn't
        enough -- this also catches a first-inference failure, drops that
        one session to CPU, and retries once, so a GPU path that's broken
        for a specific model degrades to a working CPU path instead of
        crashing indexing or search."""
        try:
            return run_fn()
        except Exception as e:
            current_provider = self.image_provider if which == "image" else self.text_provider
            if current_provider == "CPUExecutionProvider":
                raise  # already on CPU -- nothing left to fall back to
            print(
                f"[clip_model] {which} encoder failed on {current_provider} at inference time "
                f"({e}); falling back that session to CPU",
                file=sys.stderr,
            )
            path = self._image_path if which == "image" else self._text_path
            session, provider = self._make_session(path, "cpu")
            if which == "image":
                self._image_session, self.image_provider = session, provider
            else:
                self._text_session, self.text_provider = session, provider
            return run_fn()

    def embed_images(self, batch: np.ndarray) -> np.ndarray:
        """batch: (N, 3, 224, 224) float32 -> (N, 512) float32, L2-normalized."""
        assert self._image_session is not None, "call load() first"

        def _run():
            (out,) = self._image_session.run(None, {"pixel_values": batch.astype(np.float32)})
            return out

        return self._run_with_fallback("image", _run)

    def embed_text(self, texts: list[str]) -> np.ndarray:
        assert self._text_session is not None, "call load() first"
        tokens = self._tokenizer(texts)

        def _run():
            (out,) = self._text_session.run(None, {"token_ids": tokens})
            return out

        return self._run_with_fallback("text", _run)
