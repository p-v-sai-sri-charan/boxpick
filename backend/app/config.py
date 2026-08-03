import os
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent

# Overridable via env var: in dev mode this defaults to backend/models, but
# the packaged app ships the (large) ONNX models + tokenizer data as an
# Electron extraResources folder sitting next to the frozen sidecar rather
# than inside the PyInstaller bundle itself, so they're swappable/updatable
# independent of the backend binary (per the plan's packaging design).
MODELS_DIR = Path(os.environ.get("MODELS_DIR", BACKEND_ROOT / "models"))

# Where the app stores its DB/thumbnails/etc. Overridable via env var so the
# Electron main process can point this at the per-OS user-data directory
# (app.getPath('userData')) once M3 wires that up. Defaults to a local
# ./data folder for CLI/dev use in M1.
APP_DATA_DIR = Path(os.environ.get("APP_DATA_DIR", BACKEND_ROOT / "data"))
THUMBNAILS_DIR = APP_DATA_DIR / "thumbnails"
DB_PATH = APP_DATA_DIR / "library.db"
LOGS_DIR = APP_DATA_DIR / "logs"

THUMBNAIL_SIZE = 320  # longest edge, px
CLIP_IMAGE_SIZE = 224  # ViT-B/32 input resolution
EMBEDDING_DIM = 512

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".tif", ".tiff", ".webp"}

INDEX_BATCH_SIZE = 16

# Unset by default -- licensing/trial gating fails OPEN when this is empty
# (see app/licensing/service.py), so the app runs fully unrestricted until
# someone actually deploys trial-service/ and points this at it. Never
# hardcode a real URL here; set it via env var per the plan's per-machine
# config.
LICENSING_SERVICE_URL = os.environ.get("LICENSING_SERVICE_URL", "").strip()
TRIAL_DAYS = 14


def ensure_app_dirs() -> None:
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    THUMBNAILS_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
