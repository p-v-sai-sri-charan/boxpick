from __future__ import annotations

from datetime import datetime
from fractions import Fraction

import exifread


def _ratio_to_degrees(values) -> float:
    d, m, s = (Fraction(v.num, v.den) for v in values)
    return float(d + m / 60 + s / 3600)


def extract(path: str) -> dict:
    """Returns {date_taken: iso-str|None, gps_lat: float|None, gps_lon: float|None}."""
    result = {"date_taken": None, "gps_lat": None, "gps_lon": None}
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

    return result
