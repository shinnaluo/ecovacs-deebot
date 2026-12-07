"""Services: turn the two support chores into one click.

``scan_unknown_classes`` reads the Ecovacs warning out of ``homeassistant.log``
so nobody has to grep for a class id, and ``pin_class`` writes the answer into
``deebot_classes.json`` without hand-editing JSON.

Both are thin: parsing lives in :mod:`discovery`, file writing in
:mod:`class_map`, registration in :mod:`hardware`.
"""

from __future__ import annotations

import logging

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .class_map import remove_class, set_class
from .const import (
    CLASS_MAP_FILE,
    CONF_DEVICE_CLASS,
    CONF_PROFILE,
    DOMAIN,
    ECOVACS_DOMAIN,
    LOG_FILE,
    PROFILE_AUTO,
)
from .discovery import scan_log
from .hardware import (
    client_version,
    health,
    native_module_exists,
    register,
    registered,
    seam_status,
    unregister,
)
from .profiles import PROFILES

_LOGGER = logging.getLogger(__name__)

SERVICE_PIN_CLASS = "pin_class"
SERVICE_UNPIN_CLASS = "unpin_class"
SERVICE_ADOPT_DETECTED = "adopt_detected"
SERVICE_SCAN_UNKNOWN = "scan_unknown_classes"
SERVICE_CHECK_CLASSES = "check_classes"

#: Same shape the config flow accepts.
DEVICE_CLASS_PATTERN = r"^[a-z0-9]{4,32}$"
KNOWN_PROFILES = [PROFILE_AUTO, *PROFILES]

PIN_CLASS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_DEVICE_CLASS): cv.matches_regex(DEVICE_CLASS_PATTERN),
        vol.Optional(CONF_PROFILE, default=PROFILE_AUTO): vol.In(KNOWN_PROFILES),
    }
)

UNPIN_CLASS_SCHEMA = vol.Schema(
    {vol.Required(CONF_DEVICE_CLASS): cv.matches_regex(DEVICE_CLASS_PATTERN)}
)

ADOPT_SCHEMA = vol.Schema(
    {vol.Optional(CONF_PROFILE, default=PROFILE_AUTO): vol.In(KNOWN_PROFILES)}
)

CHECK_SCHEMA = vol.Schema(
    {vol.Optional(CONF_DEVICE_CLASS): cv.matches_regex(DEVICE_CLASS_PATTERN)}
)


async def async_reload_ecovacs(hass: HomeAssistant) -> None:
    """Reload every loaded Ecovacs entry so it re-reads the capability table."""
    entries = hass.config_entries.async_entries(ECOVACS_DOMAIN)
    if not entries:
        _LOGGER.warning(
            "No Ecovacs config entry found. Add Ecovacs (login only) first, "
            "then reload this integration."
        )
        return

    for entry in entries:
        # Only reload loaded entries: a failed one is retried by Home Assistant
        # on its own, and reloading it here would fight that retry logic.
        if entry.state is not ConfigEntryState.LOADED:
            continue
        _LOGGER.info("Reloading Ecovacs entry %s", entry.title)
        await hass.config_entries.async_reload(entry.entry_id)


async def _async_apply(hass: HomeAssistant) -> None:
    """Reload our entries (or just Ecovacs when there are none)."""
    entries = hass.config_entries.async_entries(DOMAIN)
    for entry in entries:
        # Reloading our own entries re-applies the catch-all and syncs issues,
        # and each setup reloads Ecovacs as well.
        await hass.config_entries.async_reload(entry.entry_id)
    if not entries:
        await async_reload_ecovacs(hass)


async def _async_pin(hass: HomeAssistant, device_class: str, profile: str) -> None:
    """Write one class into ``deebot_classes.json`` and apply it."""
    path = hass.config.path(CLASS_MAP_FILE)

    try:
        await hass.async_add_executor_job(set_class, path, device_class, profile)
    except (OSError, ValueError) as err:
        raise HomeAssistantError(
            f"Could not write {CLASS_MAP_FILE}: {err}. Fix the file by hand "
            "and try again - nothing was overwritten."
        ) from err

    try:
        await hass.async_add_executor_job(register, device_class, profile)
    except Exception as err:  # noqa: BLE001 - surface the real reason
        raise HomeAssistantError(f"Could not register {device_class}: {err}") from err

    _LOGGER.info("Pinned %s to profile %s in %s", device_class, profile, CLASS_MAP_FILE)


async def _async_pin_class(hass: HomeAssistant, call: ServiceCall) -> None:
    await _async_pin(hass, call.data[CONF_DEVICE_CLASS], call.data[CONF_PROFILE])
    await _async_apply(hass)


async def _async_unpin_class(hass: HomeAssistant, call: ServiceCall) -> None:
    """Remove one class from the file and from the running process."""
    device_class: str = call.data[CONF_DEVICE_CLASS]

    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.unique_id == device_class:
            raise HomeAssistantError(
                f"{device_class} is still used by config entry "
                f"'{entry.title}'. Delete that entry first, then unpin."
            )

    path = hass.config.path(CLASS_MAP_FILE)
    try:
        await hass.async_add_executor_job(remove_class, path, device_class)
    except (OSError, ValueError) as err:
        raise HomeAssistantError(
            f"Could not write {CLASS_MAP_FILE}: {err}. Nothing was changed."
        ) from err

    await hass.async_add_executor_job(unregister, device_class)
    await _async_apply(hass)
    _LOGGER.info("Unpinned %s and removed it from %s", device_class, CLASS_MAP_FILE)


async def _async_adopt_detected(
    hass: HomeAssistant, call: ServiceCall
) -> ServiceResponse:
    """Pin every class the log complains about, skipping what upstream already has."""
    profile: str = call.data[CONF_PROFILE]
    found = await hass.async_add_executor_job(scan_log, hass.config.path(LOG_FILE))
    pinned = set(hass.data.get(DOMAIN, {}).get("pinned", set()))

    added: list[str] = []
    skipped: list[dict[str, str]] = []
    for item in found:
        device_class = str(item["device_class"])
        if device_class in pinned:
            skipped.append({"device_class": device_class, "reason": "already pinned"})
            continue
        if await hass.async_add_executor_job(native_module_exists, device_class):
            skipped.append(
                {"device_class": device_class, "reason": "upstream supports it"}
            )
            continue
        try:
            await _async_pin(hass, device_class, profile)
        except HomeAssistantError as err:
            skipped.append({"device_class": device_class, "reason": str(err)})
            continue
        added.append(device_class)

    if added:
        await _async_apply(hass)

    return {"pinned": added, "skipped": skipped, "profile": profile}


async def _async_scan_unknown(
    hass: HomeAssistant, call: ServiceCall
) -> ServiceResponse:
    """Return the classes Ecovacs complained about, with their device names."""
    found = await hass.async_add_executor_job(scan_log, hass.config.path(LOG_FILE))
    pinned = set(hass.data.get(DOMAIN, {}).get("pinned", set()))
    return {
        "log": LOG_FILE,
        "count": len(found),
        "classes": found,
        "already_pinned": [
            item["device_class"] for item in found if item["device_class"] in pinned
        ],
    }


async def _async_check_classes(
    hass: HomeAssistant, call: ServiceCall
) -> ServiceResponse:
    """Resolve the pinned classes for real and report what breaks."""
    requested: str | None = call.data.get(CONF_DEVICE_CLASS)
    pinned = set(hass.data.get(DOMAIN, {}).get("pinned", ()))
    classes = [requested] if requested else sorted(set(registered()) | pinned)

    report = await hass.async_add_executor_job(health, classes)

    return {
        "deebot_client": client_version(),
        "seam": await hass.async_add_executor_job(seam_status),
        "classes": report,
        "healthy": all(item["resolves"] for item in report.values()),
        "checked": len(report),
    }


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the services once per process."""
    if hass.services.has_service(DOMAIN, SERVICE_PIN_CLASS):
        return

    async def handle_pin(call: ServiceCall) -> None:
        await _async_pin_class(hass, call)

    async def handle_unpin(call: ServiceCall) -> None:
        await _async_unpin_class(hass, call)

    async def handle_adopt(call: ServiceCall) -> ServiceResponse:
        return await _async_adopt_detected(hass, call)

    async def handle_scan(call: ServiceCall) -> ServiceResponse:
        return await _async_scan_unknown(hass, call)

    async def handle_check(call: ServiceCall) -> ServiceResponse:
        return await _async_check_classes(hass, call)

    hass.services.async_register(
        DOMAIN, SERVICE_PIN_CLASS, handle_pin, schema=PIN_CLASS_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_UNPIN_CLASS, handle_unpin, schema=UNPIN_CLASS_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_ADOPT_DETECTED,
        handle_adopt,
        schema=ADOPT_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SCAN_UNKNOWN,
        handle_scan,
        schema=vol.Schema({}),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CHECK_CLASSES,
        handle_check,
        schema=CHECK_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
