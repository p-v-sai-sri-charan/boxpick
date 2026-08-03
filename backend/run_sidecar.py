"""Production entrypoint for the PyInstaller-frozen sidecar. Electron spawns
the frozen executable built from this script (never `python -m uvicorn`,
which requires a Python install the frozen app must not depend on).

Imports app.main directly (not via uvicorn's "app.main:app" import-string
form) so PyInstaller's static import analysis can see and bundle the whole
dependency graph -- an import string would be invisible to it.
"""
import os

import uvicorn

from app.main import app

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8756"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
