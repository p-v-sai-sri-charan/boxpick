from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.licensing import client, service

router = APIRouter()


@router.get("/license/status")
def license_status() -> dict:
    return service.get_status()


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


@router.post("/license/checkout")
def checkout(body: CheckoutRequest) -> dict:
    email = body.email.strip()
    if not email or "@" not in email:
        raise HTTPException(400, "enter a valid email address")
    if body.plan not in ("monthly", "annual"):
        raise HTTPException(400, 'plan must be "monthly" or "annual"')
    try:
        url = service.start_checkout(email, body.plan)
    except client.LicensingServiceError as e:
        raise HTTPException(502, f"couldn't reach the licensing service: {e}")
    return {"url": url}
