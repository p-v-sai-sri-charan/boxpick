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
# network re-check -- balances "must eventually re-verify a canceled
# subscription" against "the app is otherwise designed to work fully
# offline" (e.g. a laptop on a long flight shouldn't suddenly paywall
# itself mid-flight).
OFFLINE_GRACE_DAYS = 14


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def sync_on_startup() -> None:
    """Best-effort network sync, called once at sidecar startup. Never
    raises -- if the network's unavailable, get_status()'s offline grace
    period carries the app forward on whatever was last cached."""
    if not LICENSING_SERVICE_URL:
        return

    state = settings_module.get_license_state() or {}
    device_id = state.get("device_id") or get_device_id()
    state["device_id"] = device_id

    # Idempotent either way: a device with no trial yet gets one created;
    # a device that already has one just gets it reconfirmed (reconciles a
    # provisional local trial_start set during an earlier offline launch
    # with whatever the server actually has on record, which is the part
    # that matters for preventing reinstall abuse).
    try:
        result = client.register_trial(device_id)
        state["trial_start"] = result["trial_start"]
    except client.LicensingServiceError:
        if not state.get("trial_start"):
            state["trial_start"] = _now().isoformat()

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
            pass  # keep whatever was last cached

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
    """Push the first-run profile (name/email/phone) + app version + OS to
    the licensing service so the install shows up in the count and can be
    emailed later. No-op with no profile yet or when already synced (unless
    `force`). Best-effort -- a failure is retried on the next launch."""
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
        pass  # retried next launch


def activate(email: str) -> dict:
    """User-initiated from the Activate flow: check this email's
    subscription status right now and, if active, remember it for future
    offline use. Unlike sync_on_startup(), a failure here is real and
    surfaced to the UI rather than silently swallowed."""
    result = client.get_license_status(email)
    state = settings_module.get_license_state() or {"device_id": get_device_id()}
    state["email"] = email
    state["subscription_status"] = result.get("status")
    state["plan"] = result.get("plan")
    state["provider"] = result.get("provider")
    state["current_period_end"] = result.get("current_period_end")
    state["last_validated_at"] = _now().isoformat()
    settings_module.set_license_state(state)
    return get_status()


def start_checkout(email: str, plan: str, provider: str | None = None) -> dict:
    """Returns {url, provider} -- the licensing service picks Razorpay for
    India and Stripe elsewhere (or the single configured provider), unless
    `provider` forces one."""
    return client.create_checkout_session(email, plan, provider)


def get_pricing(provider: str | None = None) -> dict:
    if not LICENSING_SERVICE_URL:
        return {"configured": False}
    return client.get_pricing(provider)


def get_status() -> dict:
    """Pure local computation, no network call -- safe to call on every
    gated request (search, indexing). configured=False means licensing
    isn't set up at all (no LICENSING_SERVICE_URL configured anywhere),
    in which case the app is always allowed; this is the fail-open default
    every dev/test environment runs in until someone actually deploys
    trial-service/ and sets the env var."""
    if not LICENSING_SERVICE_URL:
        return {"configured": False, "allowed": True, "state": "unconfigured"}

    state = settings_module.get_license_state() or {}
    trial_start = _parse(state.get("trial_start"))
    now = _now()

    trial_days_left = None
    trial_expired = True
    if trial_start:
        trial_end = trial_start + timedelta(days=TRIAL_DAYS)
        trial_days_left = max(0, math.ceil((trial_end - now).total_seconds() / 86400))
        trial_expired = now >= trial_end
    else:
        # Licensing was just configured and sync_on_startup() hasn't run
        # yet (or has never succeeded) -- don't lock someone out before
        # their trial has even been established.
        return {"configured": True, "allowed": True, "state": "pending"}

    if not trial_expired:
        return {"configured": True, "allowed": True, "state": "trial", "trial_days_left": trial_days_left}

    last_validated = _parse(state.get("last_validated_at"))
    within_grace = last_validated is not None and (now - last_validated) <= timedelta(days=OFFLINE_GRACE_DAYS)
    subscription_active = state.get("subscription_status") == "active"

    if subscription_active and within_grace:
        return {
            "configured": True,
            "allowed": True,
            "state": "active",
            "plan": state.get("plan"),
            "provider": state.get("provider"),
            "current_period_end": state.get("current_period_end"),
            "last_validated_at": state.get("last_validated_at"),
        }

    return {
        "configured": True,
        "allowed": False,
        "state": "expired",
        "email": state.get("email"),
        "subscription_status": state.get("subscription_status"),
    }


def require_active() -> None:
    """FastAPI dependency for the two things the plan actually gates -- new
    search and new indexing. Everything else (browsing already-indexed
    people/places/moods/documents, collections, on-this-day, duplicates)
    stays available on an expired trial: nothing already built gets taken
    away, only *new* AI work stops until the user subscribes."""
    status = get_status()
    if not status.get("allowed", True):
        # Plain string detail, matching every other HTTPException in this
        # codebase -- Electron's sidecar.call() wraps body.detail directly
        # in `new Error(...)`, which mangles a dict detail into the useless
        # "[object Object]" once it reaches the renderer. The renderer
        # re-fetches GET /license/status itself for the structured state
        # (trial_days_left etc.) rather than parsing it out of an error.
        raise HTTPException(402, "Your BoxPick trial has ended -- subscribe to keep searching and indexing.")
