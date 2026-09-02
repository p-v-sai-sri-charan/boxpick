from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.licensing import client, service

router = APIRouter()


@router.get("/license/status")
def license_status() -> dict:
    return service.get_status()


@router.get("/license/pricing")
def license_pricing(provider: str | None = None) -> dict:
    """Provider/currency/amounts for this machine's checkout (so the paywall
    can label the buttons). Falls back to {configured: false} when licensing
    isn't set up."""
    if provider is not None and provider not in ("stripe", "razorpay"):
        raise HTTPException(400, 'provider must be "stripe" or "razorpay"')
    try:
        return service.get_pricing(provider)
    except client.LicensingServiceError as e:
        raise HTTPException(502, f"couldn't reach the licensing service: {e}")


class ActivateRequest(BaseModel):
    email: str


@router.post("/license/activate")
def activate(body: ActivateRequest) -> dict:
    email = body.email.strip()
    if not email or "@" not in email:
        raise HTTPException(400, "enter a valid email address")
    try:
        return service.activate(email)
    except client.LicensingServiceError as e:
        raise HTTPException(502, f"couldn't reach the licensing service: {e}")


class CheckoutRequest(BaseModel):
    email: str
    plan: str  # "monthly" | "annual"
    provider: str | None = None  # force "stripe" | "razorpay"; default = auto by region


@router.post("/license/checkout")
def checkout(body: CheckoutRequest) -> dict:
    email = body.email.strip()
    if not email or "@" not in email:
        raise HTTPException(400, "enter a valid email address")
    if body.plan not in ("monthly", "annual"):
        raise HTTPException(400, 'plan must be "monthly" or "annual"')
    if body.provider is not None and body.provider not in ("stripe", "razorpay"):
        raise HTTPException(400, 'provider must be "stripe" or "razorpay"')
    try:
        result = service.start_checkout(email, body.plan, body.provider)
    except client.LicensingServiceError as e:
        raise HTTPException(502, f"couldn't reach the licensing service: {e}")
    return {"url": result["url"], "provider": result.get("provider")}
