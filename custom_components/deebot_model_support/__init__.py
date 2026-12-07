"""Deebot Model Support.

Bridges the gap between deebot-client (protocol / capabilities) and the official
Ecovacs integration (entities) for device classes the library does not ship yet.

Three layers of "how does my model get supported":

1. one config entry per device class, each with its own capability profile;
2. ``deebot_classes.json`` in the config directory for bulk/declarative mapping;
3. an optional catch-all finder that answers *any* unknown class with the
   configured default profile.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.typing import ConfigType

from . import finder
from .class_map import ClassMap, load_class_map
from .const import (
    CLASS_MAP_FILE,
    CONF_AUTO_UNKNOWN,
    CONF_DEVICE_CLASS,
    CONF_PROFILE,
    DEFAULT_DEVICE_CLASS,
    DOMAIN,
    ECOVACS_DOMAIN,
    PROFILE_AUTO,
)
from .hardware import (
    HARDWARE_PACKAGE,
    Registration,
    clear_negative_cache,
    device_info_for,
    register,
)

_LOGGER = logging.getLogger(__name__)

type DeebotModelSupportConfigEntry = ConfigEntry[Registration]


def _entry_settings(entry: ConfigEntry | None) -> tuple[str, str, bool]:
    """Return (device_class, profile, auto_unknown) for a config entry."""
    if entry is None:
        return DEFAULT_DEVICE_CLASS, PROFILE_AUTO, False
    options = entry.options
    data = entry.data
    return (
        options.get(CONF_DEVICE_CLASS)
        or data.get(CONF_DEVICE_CLASS)
        or DEFAULT_DEVICE_CLASS,
        options.get(CONF_PROFILE) or data.get(CONF_PROFILE) or PROFILE_AUTO,
        bool(options.get(CONF_AUTO_UNKNOWN, data.get(CONF_AUTO_UNKNOWN, False))),
    )


async def _async_class_map(hass: HomeAssistant) -> ClassMap:
    """Read and validate ``deebot_classes.json`` if present."""
    class_map = await hass.async_add_executor_job(
        load_class_map, hass.config.path(CLASS_MAP_FILE)
    )
    for problem in class_map.errors:
        _LOGGER.error("%s: %s", CLASS_MAP_FILE, problem)
    return class_map


async def _async_register_class_map(hass: HomeAssistant, class_map: ClassMap) -> None:
    """Register every explicitly listed class, best effort."""
    for device_class, profile in class_map.classes.items():
        try:
            await hass.async_add_executor_job(register, device_class, profile)
        except Exception as err:  # noqa: BLE001 - one bad line must not stop boot
            _LOGGER.error(
                "%s: could not register %s with %s: %s",
                CLASS_MAP_FILE,
                device_class,
                profile,
                err,
            )


async def _async_apply_catch_all(hass: HomeAssistant, class_map: ClassMap) -> None:
    """Enable or disable the unknown-class finder according to configuration."""
    default_profile = class_map.default
    enabled = default_profile is not None

    for entry in hass.config_entries.async_entries(DOMAIN):
        _device_class, profile, auto_unknown = _entry_settings(entry)
        if auto_unknown:
            enabled = True
            default_profile = default_profile or profile

    if not enabled:
        if await hass.async_add_executor_job(finder.uninstall):
            _LOGGER.info("Catch-all for unknown device classes disabled")
        return

    default_profile = default_profile or PROFILE_AUTO

    def provider(device_class: str):
        return device_info_for(class_map.profile_for(device_class, default_profile))

    await hass.async_add_executor_job(finder.install, HARDWARE_PACKAGE, provider)

    purged = await hass.async_add_executor_job(clear_negative_cache)
    if purged:
        _LOGGER.info(
            "Cleared %s cached 'unsupported' answer(s) so they are retried", purged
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
    """Register configured classes as early as possible."""
    class_map = await _async_class_map(hass)
    await _async_register_class_map(hass, class_map)

    for entry in hass.config_entries.async_entries(DOMAIN):
        device_class, profile, _auto = _entry_settings(entry)
        try:
            await hass.async_add_executor_job(register, device_class, profile)
        except Exception:  # noqa: BLE001 - never block startup
            # Most likely deebot-client is not installed yet; the config entry
            # setup retries once the requirements exist.
            _LOGGER.debug(
                "Early registration of %s skipped", device_class, exc_info=True
            )

    try:
        await _async_apply_catch_all(hass, class_map)
    except Exception:  # noqa: BLE001 - never block startup
        _LOGGER.debug("Catch-all setup deferred", exc_info=True)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: DeebotModelSupportConfigEntry
) -> bool:
    """Register the configured device class and wake Ecovacs up."""
    device_class, profile, _auto = _entry_settings(entry)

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

    class_map = await _async_class_map(hass)
    await _async_register_class_map(hass, class_map)
    await _async_apply_catch_all(hass, class_map)
    await _async_reload_ecovacs(hass)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: DeebotModelSupportConfigEntry
) -> bool:
    """Keep the registration.

    Unregistering would leave the already created vacuum entities without
    capabilities until the next Ecovacs reload, and the registry entry is
    harmless once the library knows the class itself.
    """
    return True
