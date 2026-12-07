"""Ecovacs diagnostics."""

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_NAME, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .const import (
    CONF_ACCOUNT_CREDENTIALS,
    CONF_OVERRIDE_MQTT_URL,
    CONF_OVERRIDE_REST_URL,
)
from .controller import EcovacsConfigEntry

REDACT_CONFIG = {
    CONF_ACCOUNT_CREDENTIALS,
    CONF_USERNAME,
    CONF_PASSWORD,
    "title",
    CONF_OVERRIDE_MQTT_URL,
    CONF_OVERRIDE_REST_URL,
}
REDACT_DEVICE = {"did", CONF_NAME, "homeId"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, config_entry: EcovacsConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    controller = config_entry.runtime_data
    diag: dict[str, Any] = {
        "config": async_redact_data(config_entry.as_dict(), REDACT_CONFIG)
    }

    diag["devices"] = [
        async_redact_data(device.device_info, REDACT_DEVICE)
        for device in controller.devices
    ]
    diag["model_support"] = {
        "default_profile": controller.support.default_profile,
        "adopt_unknown": controller.support.adopt_unknown,
        "class_map_errors": list(controller.support.class_map.errors),
        "borrowed": [
            {
                "class": device.api["class"],
                "profile": controller.support.profile_for(device.api["class"]),
            }
            for device in controller.adopted
        ],
        "not_supported": [
            {
                "device": async_redact_data(device, REDACT_DEVICE),
                "reason": reason,
            }
            for device, reason in controller.skipped
        ],
    }
    diag["legacy_devices"] = [
        async_redact_data(device.vacuum, REDACT_DEVICE)
        for device in controller.legacy_devices
    ]

    return diag
