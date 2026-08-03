from __future__ import annotations

import json
import threading

from app.config import APP_DATA_DIR, ensure_app_dirs

SETTINGS_PATH = APP_DATA_DIR / "config.json"

VALID_PROVIDER_MODES = {"auto", "cpu", "gpu"}
DEFAULT_SETTINGS = {"provider_mode": "auto", "profile": None, "license": None}

_lock = threading.Lock()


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
    """The one-time name/email/phone collected on first launch. Stored only
    in the local config.json -- BoxPick's own account system doesn't exist,
    and this is separate from the licensing state below (a user's profile
    email isn't necessarily the email they subscribe with)."""
    return load_settings().get("profile")


def set_profile(profile: dict) -> None:
    settings = load_settings()
    settings["profile"] = profile
    save_settings(settings)


def get_license_state() -> dict | None:
    """Cached locally so trial/subscription status is available offline --
    see app/licensing/service.py for how this gets populated and the grace
    period that governs how stale it's allowed to get before the app treats
    it as untrustworthy."""
    return load_settings().get("license")


def set_license_state(state: dict) -> None:
    settings = load_settings()
    settings["license"] = state
    save_settings(settings)
