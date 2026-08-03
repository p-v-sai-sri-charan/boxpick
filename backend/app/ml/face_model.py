from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from app.config import MODELS_DIR

FACE_DETECT_TARGET = 800  # resize longest edge to this before detection
FACE_EMBEDDING_DIM = 128
FACE_SCORE_THRESHOLD = 0.7


@dataclass
class DetectedFace:
    embedding: np.ndarray  # (128,) float32, L2-normalized
    aligned_crop: np.ndarray  # (112, 112, 3) BGR -- used as the face thumbnail
    score: float


class FaceEngine:
    """Wraps OpenCV's YuNet (detection) + SFace (recognition) ONNX models.
    Both ship pre-built alignment/preprocessing in their C++ implementation
    (5-point landmark affine alignment before embedding), which is why this
    goes through cv2's wrapper classes rather than raw ONNX Runtime like the
    CLIP models -- reimplementing that alignment math by hand isn't worth it
    for a well-established, purpose-built pair of models."""

    def __init__(self, models_dir=MODELS_DIR):
        self._detector_path = str(models_dir / "faces" / "face_detection_yunet.onnx")
        self._recognizer_path = str(models_dir / "faces" / "face_recognition_sface.onnx")
        self._recognizer = None

    def load(self) -> None:
        self._recognizer = cv2.FaceRecognizerSF_create(self._recognizer_path, "")

    def detect_faces(self, bgr_image: np.ndarray) -> list[DetectedFace]:
        """bgr_image: full-resolution image as loaded by cv2.imread (or
        converted from PIL via cv2.cvtColor(..., COLOR_RGB2BGR))."""
        assert self._recognizer is not None, "call load() first"

        h, w = bgr_image.shape[:2]
        scale = FACE_DETECT_TARGET / max(h, w)
        # Detecting on the full resolution (often 6000x8000 for phone
        # photos) silently returns zero faces -- YuNet's anchors are
        # calibrated for modest input sizes. Downscaling first fixes this
        # and is also far faster; embedding quality at ~800px is still fine
        # since SFace's aligned input is only 112x112 either way.
        if scale < 1.0:
            resized = cv2.resize(bgr_image, (round(w * scale), round(h * scale)))
        else:
            resized = bgr_image
        rh, rw = resized.shape[:2]

        detector = cv2.FaceDetectorYN_create(
            self._detector_path, "", (rw, rh), score_threshold=FACE_SCORE_THRESHOLD
        )
        _, faces = detector.detect(resized)
        if faces is None:
            return []

        results = []
        for face in faces:
            aligned = self._recognizer.alignCrop(resized, face)
            embedding = self._recognizer.feature(aligned)[0]
            norm = np.linalg.norm(embedding)
            if norm > 0:
                embedding = embedding / norm
            results.append(DetectedFace(embedding=embedding.astype(np.float32), aligned_crop=aligned, score=float(face[-1])))
        return results
