"""Deebot X11 Pro Support.

Bridges the gap between deebot-client (protocol / capabilities) and the official
Ecovacs integration (entities) for device classes the library does not ship yet.
The only job of this integration is to make the class resolvable before the
Ecovacs config entry starts talking to the robot.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_DEVICE_CLASS,
    CONF_PROFILE,
    DEFAULT_DEVICE_CLASS,
    DOMAIN,
    ECOVACS_DOMAIN,
    PROFILE_AUTO,
)
from .hardware import Registration, register

_LOGGER = logging.getLogger(__name__)

type DeebotX11ProConfigEntry = ConfigEntry[Registration]


def _entry_settings(entry: ConfigEntry | None) -> tuple[str, str]:
    """Return (device_class, profile) for a config entry."""
    if entry is None:
        return DEFAULT_DEVICE_CLASS, PROFILE_AUTO
    return (
        entry.options.get(CONF_DEVICE_CLASS)
        or entry.data.get(CONF_DEVICE_CLASS)
        or DEFAULT_DEVICE_CLASS,
        entry.options.get(CONF_PROFILE) or entry.data.get(CONF_PROFILE) or PROFILE_AUTO,
    )


async def _async_reload_ecovacs(hass: HomeAssistant) -> None:
    """Reload Ecovacs so it re-reads the capability table."""
    entries = hass.config_entries.async_entries(ECOVACS_DOMAIN)
    if not entries:
        _LOGGER.warning(
            "No Ecovacs config entry found. Add Ecovacs (login only) first, "
            "then reload this integration."
        )
        return

    for entry in entries:
        # Only reload loaded entries: a failed one is retried by Home Assistant
        # on its own, and reloading it here would fight the retry logic.
        if entry.state is not ConfigEntryState.LOADED:
            continue
        _LOGGER.info("Reloading Ecovacs entry %s", entry.title)
        await hass.config_entries.async_reload(entry.entry_id)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the device class as early as possible."""
    entries = hass.config_entries.async_entries(DOMAIN)
    device_class, profile = _entry_settings(entries[0] if entries else None)

    try:
        await hass.async_add_executor_job(register, device_class, profile)
    except Exception:  # noqa: BLE001 - never block startup
        # Most likely deebot-client is not installed yet (Ecovacs is added
        # later) - async_setup_entry will retry once the requirements exist.
        _LOGGER.debug("Early device class registration skipped", exc_info=True)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: DeebotX11ProConfigEntry
) -> bool:
    """Register the configured device class and wake Ecovacs up."""
    device_class, profile = _entry_settings(entry)

    try:
        registration = await hass.async_add_executor_job(
            register, device_class, profile
        )
    except Exception as err:  # noqa: BLE001 - surface the reason in the UI
        _LOGGER.exception("Could not register device class %s", device_class)
        raise ConfigEntryNotReady(
            f"Device class {device_class} could not be registered: {err}"
        ) from err

    entry.runtime_data = registration
    await _async_reload_ecovacs(hass)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: DeebotX11ProConfigEntry
) -> bool:
    """Keep the registration.

    Unregistering would leave the already created vacuum entities without
    capabilities until the next Ecovacs reload, and the registry entry is
    harmless once the library knows the class itself.
    """
    return True
