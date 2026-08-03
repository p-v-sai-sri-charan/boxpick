# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the BoxPick sidecar (M4).

--onedir build (not --onefile): a folder Electron can bundle as-is via
extraResources and spawn directly, with faster startup and no temp-dir
self-extraction (which also trips AV false-positive heuristics).

ONNX model files and the geocoding dataset are deliberately NOT bundled here
-- they ship as a separate Electron extraResources folder next to this
sidecar (see MODELS_DIR in app/config.py), so they stay swappable
independent of the backend binary. This spec only bundles the Python
runtime + libraries the sidecar code itself needs.
"""
import os

import sqlite_vec
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

block_cipher = None

binaries = []
binaries += collect_dynamic_libs("pillow_heif")
binaries += collect_dynamic_libs("cv2")

# Non-.py files referenced by relative/__file__ path at runtime aren't
# auto-collected by PyInstaller's import analysis and must be listed here
# explicitly:
#  - sqlite_vec's native extension (vec0.dll), loaded via a path computed
#    from __file__, not Python import machinery.
#  - app/db/schema.sql, read via Path(__file__).with_name(...).
#  - rapidocr_onnxruntime ships its own ONNX detection/recognition/
#    classification models plus config.yaml inside the package directory
#    (same class of issue as sqlite_vec/schema.sql above).
sqlite_vec_dir = os.path.dirname(sqlite_vec.__file__)
datas = [
    (os.path.join(sqlite_vec_dir, "vec0.dll"), "sqlite_vec"),
    ("app/db/schema.sql", "app/db"),
]
datas += collect_data_files("rapidocr_onnxruntime")

a = Analysis(
    ["run_sidecar.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Build-time-only deps (model export) -- must never end up in the
        # frozen bundle. Nothing on the runtime import path references these
        # (see app/ml/tokenizer.py), but excludes[] is cheap insurance.
        "torch",
        "torchvision",
        "open_clip",
        "onnx",
        "onnxscript",
        "onnxsim",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="boxpick-backend",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="boxpick-backend",
)
