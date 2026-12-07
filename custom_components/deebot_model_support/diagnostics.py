"""Diagnostics support for Deebot Model Support."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from . import finder
from .class_map import load_class_map
from .const import CLASS_MAP_FILE, LOG_FILE
from .discovery import scan_log
from .hardware import available_profiles, client_version, registered, seam_status


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Expose what the integration did - useful when opening an issue.

    Contains no account data, tokens or device identifiers beyond the device
    class the user typed in.
    """
    class_map = await hass.async_add_executor_job(
        load_class_map, hass.config.path(CLASS_MAP_FILE)
    )
    detected = await hass.async_add_executor_job(scan_log, hass.config.path(LOG_FILE))

    return {
        "deebot_client": {
            "version": client_version(),
            "seam": seam_status(),
        },
        "available_profiles": [
            {"key": profile.key, "model": profile.model, "module": profile.module}
            for profile in available_profiles()
        ],
        "registered": {
            device_class: {
                "profile": registration.profile.key if registration.profile else None,
                "model": registration.profile.model if registration.profile else None,
                "donor_module": (
                    registration.profile.module if registration.profile else None
                ),
                "mechanism": registration.mechanism,
            }
            for device_class, registration in registered().items()
        },
        "catch_all": {
            "enabled": finder.is_installed(),
            "intercepted_classes": list(finder.intercepted()),
        },
        "class_map": {
            "file": CLASS_MAP_FILE,
            "present": bool(class_map.classes or class_map.default),
            "default": class_map.default,
            "classes": class_map.classes,
            "errors": list(class_map.errors),
        },
        "log_scan": {
            "file": LOG_FILE,
            "detected": detected,
        },
        "entry": {
            "unique_id": entry.unique_id,
            "data": dict(entry.data),
            "options": dict(entry.options),
        },
    }
