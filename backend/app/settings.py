from __future__ import annotations

import hashlib
import hmac
import json
import threading
from datetime import datetime, timezone

from app.config import APP_DATA_DIR, ensure_app_dirs

SETTINGS_PATH = APP_DATA_DIR / "config.json"

VALID_PROVIDER_MODES = {"auto", "cpu", "gpu"}
DEFAULT_SETTINGS = {"provider_mode": "auto", "profile": None, "license": None}

_lock = threading.Lock()

# ---------------------------------------------------------------------------
# Tamper-evidence for the local `license` block.
#
# The block is HMAC-SHA256 signed with a key baked into the app. This is
# obfuscation-grade, not real crypto secrecy -- anyone disassembling the
# frozen binary can recover the key. The point is only to raise the bar for
# unlocking the app from "edit one field in config.json" (30 seconds, no
# tools) to "patch the binary". For a low-priced consumer app that's the
# right amount of effort to spend on this.
#
#   _v      : state-format version. Absent => pre-hardening state, migrated
#             once (trusted, then re-signed). Present + bad/missing _sig =>
#             tampering.
#   _sig    : HMAC of the block (all keys except _sig), canonical JSON.
#   _first_seen / _max_seen : see app/licensing/service.py (clock-rollback
#             and offline-abuse guards). Covered by _sig.
# ---------------------------------------------------------------------------
# 32-byte HMAC key, derived from a fixed seed so there's no hex-length
# footgun. Obfuscation-grade -- baked into the frozen binary either way.
_STATE_KEY = hashlib.sha256(b"boxpick.license-state.v2.7f3a9c1e").digest()
_STATE_VERSION = 2


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical(state: dict) -> bytes:
    body = {k: v for k, v in state.items() if k != "_sig"}
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sign(state: dict) -> str:
    return hmac.new(_STATE_KEY, _canonical(state), hashlib.sha256).hexdigest()


def load_settings() -> dict:
    ensure_app_dirs()
    if not SETTINGS_PATH.exists():
        return dict(DEFAULT_SETTINGS)
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return {**DEFAULT_SETTINGS, **data}
    except (json.JSONDecodeError, OSError):
        return dict(DEFAULT_SETTINGS)


def save_settings(settings: dict) -> None:
    ensure_app_dirs()
    with _lock:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2)


def get_provider_mode() -> str:
    return load_settings().get("provider_mode", "auto")


def set_provider_mode(mode: str) -> None:
    if mode not in VALID_PROVIDER_MODES:
        raise ValueError(f"provider_mode must be one of {sorted(VALID_PROVIDER_MODES)}")
    settings = load_settings()
    settings["provider_mode"] = mode
    save_settings(settings)


def get_profile() -> dict | None:
    return load_settings().get("profile")


def set_profile(profile: dict) -> None:
    settings = load_settings()
    settings["profile"] = profile
    save_settings(settings)


def get_license_state() -> dict | None:
    """The locally cached trial/subscription state.

    Returns None when there's genuinely no state yet. Otherwise returns the
    dict, with `_untrusted: True` added when the signature is missing or
    wrong on a state that *should* have been signed (i.e. tampering) -- the
    caller (licensing/service.py) decides what to do with that. A
    pre-hardening state (no `_v`) is trusted once and re-signed on the next
    write."""
    raw = load_settings().get("license")
    if not raw or not isinstance(raw, dict):
        return None

    if "_v" not in raw:
        # Legacy state from before signing existed -- trust it this once;
        # set_license_state() will stamp _v + _sig on the next write.
        return {**raw, "_legacy": True}

    expected = _sign(raw)
    provided = raw.get("_sig")
    if not provided or not hmac.compare_digest(expected, str(provided)):
        return {**{k: v for k, v in raw.items() if k != "_sig"}, "_untrusted": True}

    return {k: v for k, v in raw.items() if k != "_sig"}


def set_license_state(state: dict) -> None:
    """Persist the trial/subscription state, signed and with the
    tamper/rollback bookkeeping fields advanced."""
    clean = {k: v for k, v in state.items() if k not in ("_sig", "_untrusted", "_legacy")}
    clean["_v"] = _STATE_VERSION

    now = _now_iso()
    if not clean.get("_first_seen"):
        # Backdate to the trial start on migration so a long-standing install
        # isn't treated as a brand-new one by the setup-grace check.
        clean["_first_seen"] = clean.get("trial_start") or now
    prev_max = clean.get("_max_seen") or ""
    clean["_max_seen"] = max(prev_max, now)

    clean["_sig"] = _sign(clean)

    settings = load_settings()
    settings["license"] = clean
    save_settings(settings)
