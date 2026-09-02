from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from app.config import LICENSING_SERVICE_URL

# Cloudflare's managed WAF blocks the default "Python-urllib/x.y" User-Agent
# outright (HTTP 403, error 1010). Any real UA gets through -- identify the
# client explicitly.
_USER_AGENT = "BoxPick-Licensing-Client/1.0"

# A fixed shared value sent on every request. Obfuscation-grade (it's in the
# frozen binary) -- it only stops random internet traffic from writing to the
# worker's tables. The worker checks it via the CLIENT_TOKEN secret; if that
# secret is unset the check is skipped.
_CLIENT_TOKEN = "bpc_2f9a4e17c6d340b8ae5f21730c9b6e84"


class LicensingServiceError(Exception):
    pass


def _request(method: str, path: str, body: dict | None = None, timeout: float = 5.0) -> dict:
    if not LICENSING_SERVICE_URL:
        raise LicensingServiceError("licensing service not configured")
    url = f"{LICENSING_SERVICE_URL.rstrip('/')}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Content-Type": "application/json",
            "User-Agent": _USER_AGENT,
            "X-BoxPick-Client": _CLIENT_TOKEN,
        },
    )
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


def register_install(payload: dict) -> dict:
    """Upsert this install's profile (name / email / phone) + app version +
    OS on the licensing service, keyed by the same hashed device_id. Powers
    the install count and the subscription confirmation email. Best-effort:
    callers swallow LicensingServiceError and retry on next launch."""
    return _request("POST", "/install/register", payload)


def get_license_status(email: str) -> dict:
    encoded = urllib.parse.quote(email)
    return _request("GET", f"/license/status?email={encoded}")


def get_pricing(provider: str | None = None) -> dict:
    """Which provider/currency/amounts the licensing service would use for
    this machine (India -> Razorpay/INR, else Stripe/USD), so the paywall can
    show the right numbers. `provider` forces a specific one."""
    path = "/pricing"
    if provider:
        path += f"?provider={urllib.parse.quote(provider)}"
    return _request("GET", path)


def create_checkout_session(email: str, plan: str, provider: str | None = None) -> dict:
    body: dict = {"email": email, "plan": plan}
    if provider:
        body["provider"] = provider
    return _request("POST", "/checkout", body)
