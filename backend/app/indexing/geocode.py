from __future__ import annotations

import reverse_geocoder as rg


def place_name(lat: float, lon: float) -> str | None:
    """Offline nearest-city reverse geocode -- no network call. Returns a
    human-readable "City, Region, Country" string, or None if lookup fails."""
    try:
        results = rg.search([(lat, lon)])
    except Exception:
        return None
    if not results:
        return None
    r = results[0]
    parts = [p for p in (r.get("name"), r.get("admin1"), r.get("cc")) if p]
    return ", ".join(parts) if parts else None
