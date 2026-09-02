"""Generate backend/models-manifest.json for the first-run model downloader.

The two large CLIP ONNX files are NOT shipped in the installer (see
electron/electron-builder.yml); the Electron app downloads them on first
launch and verifies them against this manifest.

Usage:
    python scripts/build_models_manifest.py --base-url https://models.example.com/

`--base-url` (or the BOXPICK_MODELS_BASE_URL env var) is where the files are
hosted -- e.g. a Cloudflare R2 public bucket URL. Run this after
export_clip_to_onnx.py and re-upload the files whenever they change.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"
OUT = Path(__file__).resolve().parent.parent / "models-manifest.json"

# Only the big files are externalised; faces/ and tokenizer/ stay in the
# installer (they're ~38 MB total).
EXTERNAL_FILES = ["clip_image_encoder.onnx", "clip_text_encoder.onnx"]

# Bump when the model files change so old installs re-download.
MODELS_VERSION = "clip-vit-b32-laion2b-v1"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--base-url",
        default=os.environ.get("BOXPICK_MODELS_BASE_URL", "https://models.getboxpick.com/"),
        help="URL prefix the files are served from (trailing slash added if missing)",
    )
    args = ap.parse_args()
    base_url = args.base_url if args.base_url.endswith("/") else args.base_url + "/"

    files = []
    for name in EXTERNAL_FILES:
        p = MODELS_DIR / name
        if not p.is_file():
            print(f"missing {p} -- run scripts/export_clip_to_onnx.py first", file=sys.stderr)
            return 1
        files.append({"name": name, "sha256": sha256(p), "bytes": p.stat().st_size})
        print(f"  {name}: {files[-1]['bytes'] / 1e6:.0f} MB  {files[-1]['sha256'][:16]}...")

    manifest = {"modelsVersion": MODELS_VERSION, "baseUrl": base_url, "files": files}
    OUT.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")
    if "REPLACE" in base_url:
        print("NOTE: baseUrl is still a placeholder -- pass --base-url or set BOXPICK_MODELS_BASE_URL")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
