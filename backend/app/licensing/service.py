from __future__ import annotations

import math
import os
import platform
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from app import settings as settings_module
from app.config import LICENSING_SERVICE_URL, TRIAL_DAYS
from app.licensing import client
from app.licensing.device_id import get_device_id

# How long a cached "active subscription" is trusted without a successful
# network re-check -- a laptop on a long flight shouldn't paywall itself.
OFFLINE_GRACE_DAYS = 14

# A fresh install that has never once reached the licensing service gets this
# long to get online before it's locked. First launch needs internet anyway
# (the CLIP models download then), so in practice `register_trial` always
# succeeds on run 1; this only bites someone deliberately keeping the app
# offline to dodge the trial clock.
SETUP_GRACE_DAYS = 3

# Tolerance for a legitimately-moved clock (timezone change, DST, an NTP
# correction). Anything beyond this in the past is treated as a rollback.
_CLOCK_SLACK = timedelta(hours=26)

# Locked states from this module are conveyed as allowed=False; the string
# is what require_active() raises. The renderer re-fetches GET /license/status
# for the structured `state` to show the right screen.
_MESSAGES = {
    "expired": "Your BoxPick trial has ended -- subscribe to keep searching and indexing.",
    "tampered": "BoxPick's licensing data looks modified. Reinstall the app, or contact support.",
    "clock": "Your system clock is set in the past. Fix the date & time, then restart BoxPick.",
    "setup_incomplete": "BoxPick needs to reach the licensing service once. Connect to the internet and restart.",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None


def _trial_days(state: dict) -> int:
    d = state.get("trial_days")
    return int(d) if isinstance(d, (int, float)) and d > 0 else TRIAL_DAYS


def sync_on_startup() -> None:
    """Best-effort network sync, called once at sidecar startup. Never
    raises. Establishes/reconciles the trial with the server and refreshes
    the cached subscription state."""
    if not LICENSING_SERVICE_URL:
        return

    raw = settings_module.get_license_state() or {}
    if raw.get("_untrusted"):
        # The local state was modified outside the app. Don't carry any of
        # its subscription/trial claims forward -- rebuild from the server.
        state = {"device_id": raw.get("device_id") or get_device_id()}
    else:
        state = {k: v for k, v in raw.items() if not k.startswith("_")}
        state.setdefault("device_id", get_device_id())

    try:
        result = client.register_trial(state["device_id"])
        state["trial_start"] = result["trial_start"]
        if result.get("trial_days"):
            state["trial_days"] = result["trial_days"]
    except client.LicensingServiceError:
        # Do NOT fabricate a local trial_start -- get_status() handles the
        # "no server-established trial yet" case with SETUP_GRACE_DAYS.
        pass

    email = state.get("email")
    if email:
        try:
            result = client.get_license_status(email)
            state["subscription_status"] = result.get("status")
            state["plan"] = result.get("plan")
            state["provider"] = result.get("provider")
            state["current_period_end"] = result.get("current_period_end")
            state["last_validated_at"] = _now().isoformat()
        except client.LicensingServiceError:
            pass  # keep the last-validated cache

    settings_module.set_license_state(state)
    sync_install()


def _install_payload() -> dict:
    profile = settings_module.get_profile() or {}
    return {
        "device_id": get_device_id(),
        "name": profile.get("name"),
        "email": profile.get("email"),
        "phone": profile.get("phone"),
        "app_version": os.environ.get("APP_VERSION") or None,
        "platform": platform.system() or None,
    }


def sync_install(force: bool = False) -> None:
    """Push the first-run profile to the licensing service (install count +
    confirmation email). Best-effort, retried next launch."""
    if not LICENSING_SERVICE_URL:
        return
    profile = settings_module.get_profile()
    if not profile:
        return
    if profile.get("synced_at") and not force:
        return
    try:
        client.register_install(_install_payload())
        profile["synced_at"] = _now().isoformat()
        settings_module.set_profile(profile)
    except client.LicensingServiceError:
        pass


def activate(email: str) -> dict:
    """User-initiated Activate flow: check this email's subscription right
    now and cache it. A failure here is real and surfaced to the UI."""
    result = client.get_license_status(email)
    raw = settings_module.get_license_state() or {}
    base = {} if raw.get("_untrusted") else {k: v for k, v in raw.items() if not k.startswith("_")}
    base["device_id"] = base.get("device_id") or get_device_id()
    base["email"] = email
    base["subscription_status"] = result.get("status")
    base["plan"] = result.get("plan")
    base["provider"] = result.get("provider")
    base["current_period_end"] = result.get("current_period_end")
    base["last_validated_at"] = _now().isoformat()
    settings_module.set_license_state(base)
    return get_status()


def start_checkout(email: str, plan: str, provider: str | None = None) -> dict:
    return client.create_checkout_session(email, plan, provider)


def get_pricing(provider: str | None = None) -> dict:
    if not LICENSING_SERVICE_URL:
        return {"configured": False}
    return client.get_pricing(provider)


def _locked(state_name: str, **extra) -> dict:
    return {"configured": True, "allowed": False, "state": state_name, **extra}


def get_status() -> dict:
    """Pure local computation, no network call -- safe to call on every gated
    request. `configured=False` (no LICENSING_SERVICE_URL) => always allowed."""
    if not LICENSING_SERVICE_URL:
        return {"configured": False, "allowed": True, "state": "unconfigured"}

    state = settings_module.get_license_state() or {}
    now = _now()

    # 1. Tamper-evidence: the local state was edited outside the app.
    if state.get("_untrusted"):
        return _locked("tampered")

    # 2. Clock-rollback: `now` is meaningfully behind the latest time this
    #    install has ever observed (or behind its own trial start).
    refs = [
        _parse(state.get("_max_seen")),
        _parse(state.get("trial_start")),
        _parse(state.get("last_validated_at")),
    ]
    newest = max((t for t in refs if t is not None), default=None)
    if newest is not None and now < newest - _CLOCK_SLACK:
        return _locked("clock")

    # 3. A cached active subscription wins regardless of trial state -- a
    #    paying customer must never be gated by trial/setup checks.
    last_validated = _parse(state.get("last_validated_at"))
    within_grace = last_validated is not None and (now - last_validated) <= timedelta(days=OFFLINE_GRACE_DAYS)
    if state.get("subscription_status") == "active" and within_grace:
        return {
            "configured": True,
            "allowed": True,
            "state": "active",
            "plan": state.get("plan"),
            "provider": state.get("provider"),
            "current_period_end": state.get("current_period_end"),
            "last_validated_at": state.get("last_validated_at"),
        }

    trial_start = _parse(state.get("trial_start"))

    # 4. No server-established trial yet.
    if not trial_start:
        first_seen = _parse(state.get("_first_seen"))
        if first_seen is not None and now - first_seen > timedelta(days=SETUP_GRACE_DAYS):
            return _locked("setup_incomplete")
        return {"configured": True, "allowed": True, "state": "pending"}

    # 5. Trial window.
    trial_end = trial_start + timedelta(days=_trial_days(state))
    trial_days_left = max(0, math.ceil((trial_end - now).total_seconds() / 86400))
    if now < trial_end:
        return {"configured": True, "allowed": True, "state": "trial", "trial_days_left": trial_days_left}

    return _locked("expired", email=state.get("email"), subscription_status=state.get("subscription_status"))


def require_active() -> None:
    """FastAPI dependency gating exactly two routes: new search and new
    indexing. Browsing already-indexed data stays available."""
    status = get_status()
    if not status.get("allowed", True):
        msg = _MESSAGES.get(status.get("state", ""), _MESSAGES["expired"])
        raise HTTPException(402, msg)
