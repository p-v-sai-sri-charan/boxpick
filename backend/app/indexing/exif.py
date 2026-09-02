from __future__ import annotations

import hashlib
from datetime import datetime
from fractions import Fraction

import exifread


def _ratio_to_degrees(values) -> float:
    d, m, s = (Fraction(v.num, v.den) for v in values)
    return float(d + m / 60 + s / 3600)


def _tag(tags, key: str) -> str | None:
    v = tags.get(key)
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _capture_signature(tags) -> str | None:
    """A fingerprint of the shutter actuation that produced this file, from
    EXIF alone: camera identity + precise timestamp + exposure settings.

    Two files with the same signature came from the *same photo* even if the
    pixels have been processed very differently (RAW vs JPEG, a heavy edit,
    an iPhone HEIC and its "most compatible" JPEG copy). Returns None unless
    both a camera model and an original timestamp are present -- without
    those the signal is too weak to trust.
    """
    make = _tag(tags, "Image Make")
    model = _tag(tags, "Image Model")
    when = _tag(tags, "EXIF DateTimeOriginal") or _tag(tags, "Image DateTime")
    if not model or not when:
        return None

    parts = [
        (make or "").lower(),
        model.lower(),
        when,
        _tag(tags, "EXIF SubSecTimeOriginal") or "",
        _tag(tags, "EXIF ExposureTime") or "",
        _tag(tags, "EXIF FNumber") or "",
        _tag(tags, "EXIF ISOSpeedRatings") or "",
        _tag(tags, "EXIF FocalLength") or "",
        _tag(tags, "EXIF ExposureBiasValue") or "",
    ]
    raw = "|".join(parts)
    return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()[:16]


def extract(path: str) -> dict:
    """Returns {date_taken, gps_lat, gps_lon, camera, capture_sig}. Every
    value may be None."""
    result = {
        "date_taken": None,
        "gps_lat": None,
        "gps_lon": None,
        "camera": None,
        "capture_sig": None,
    }
    try:
        with open(path, "rb") as f:
            tags = exifread.process_file(f, details=False)
    except Exception:
        return result

    for key in ("EXIF DateTimeOriginal", "Image DateTime"):
        if key in tags:
            raw = str(tags[key])
            try:
                dt = datetime.strptime(raw, "%Y:%m:%d %H:%M:%S")
                result["date_taken"] = dt.isoformat()
                break
            except ValueError:
                continue

    lat_tag = tags.get("GPS GPSLatitude")
    lat_ref = tags.get("GPS GPSLatitudeRef")
    lon_tag = tags.get("GPS GPSLongitude")
    lon_ref = tags.get("GPS GPSLongitudeRef")
    if lat_tag and lon_tag:
        try:
            lat = _ratio_to_degrees(lat_tag.values)
            lon = _ratio_to_degrees(lon_tag.values)
            if lat_ref and str(lat_ref) == "S":
                lat = -lat
            if lon_ref and str(lon_ref) == "W":
                lon = -lon
            result["gps_lat"] = lat
            result["gps_lon"] = lon
        except Exception:
            pass

    make = _tag(tags, "Image Make")
    model = _tag(tags, "Image Model")
    if model:
        result["camera"] = f"{make} {model}".strip() if make and make.lower() not in model.lower() else model

    try:
        result["capture_sig"] = _capture_signature(tags)
    except Exception:
        pass

    return result
