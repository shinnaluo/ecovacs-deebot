"""Diagnostics support for Deebot X11 Pro Support."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .hardware import available_profiles, client_version, registered


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Expose what the integration did - useful when opening an issue.

    Contains no account data, tokens or device identifiers.
    """
    registrations = registered()
    return {
        "deebot_client_version": client_version(),
        "available_profiles": [
            {"key": profile.key, "model": profile.model, "module": profile.module}
            for profile in available_profiles()
        ],
        "registered": {
            device_class: {
                "device_class": registration.device_class,
                "profile": registration.profile.key,
                "model": registration.profile.model,
                "donor_module": registration.profile.module,
                "mechanism": registration.mechanism,
            }
            for device_class, registration in registrations.items()
        },
        "config": {
            "options": dict(entry.options),
            "data": dict(entry.data),
            "domain": DOMAIN,
        },
    }
