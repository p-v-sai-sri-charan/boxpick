from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from app.config import LICENSING_SERVICE_URL


class LicensingServiceError(Exception):
    pass


def _request(method: str, path: str, body: dict | None = None, timeout: float = 5.0) -> dict:
    if not LICENSING_SERVICE_URL:
        raise LicensingServiceError("licensing service not configured")
    url = f"{LICENSING_SERVICE_URL.rstrip('/')}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise LicensingServiceError(f"HTTP {e.code}: {detail}") from e
    except urllib.error.URLError as e:
        raise LicensingServiceError(str(e.reason)) from e


def register_trial(device_id: str) -> dict:
    """Idempotent -- returns the existing trial_start if this device already
    registered one, so calling it again (e.g. on every launch, best-effort)
    never resets anything."""
    return _request("POST", "/trial/register", {"device_id": device_id})


def get_license_status(email: str) -> dict:
    encoded = urllib.parse.quote(email)
    return _request("GET", f"/license/status?email={encoded}")


def create_checkout_session(email: str, plan: str) -> dict:
    return _request("POST", "/checkout", {"email": email, "plan": plan})
