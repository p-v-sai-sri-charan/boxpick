from __future__ import annotations

import hashlib
import platform
import subprocess


def _windows_machine_guid() -> str | None:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
            return value
    except Exception:
        return None


def _macos_platform_uuid() -> str | None:
    try:
        out = subprocess.run(
            ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
            capture_output=True, text=True, timeout=5,
        ).stdout
        for line in out.splitlines():
            if "IOPlatformUUID" in line:
                return line.split('"')[-2]
    except Exception:
        pass
    return None


def get_device_id() -> str:
    """A stable, hashed per-machine identifier -- used by the licensing
    service for exactly one purpose: remembering that this device already
    started a trial, so reinstalling the app can't reset the clock. Hashed
    with SHA-256 before it ever leaves the device; nothing about the machine
    itself is ever transmitted or stored server-side (see
    trial-service/schema.sql)."""
    system = platform.system()
    raw = _windows_machine_guid() if system == "Windows" else _macos_platform_uuid() if system == "Darwin" else None
    if not raw:
        # Best-effort fallback (e.g. a locked-down VM without registry/ioreg
        # access) -- less stable across reinstalls than the OS-native IDs
        # above, but better than refusing to run at all.
        raw = platform.node()
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
