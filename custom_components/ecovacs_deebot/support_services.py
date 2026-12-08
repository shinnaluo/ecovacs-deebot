"""Services for the model-support layer.

Four chores that would otherwise mean hand-editing JSON or grepping logs:

``scan_unknown_classes``
    read the "not supported" warnings out of ``homeassistant.log``;
``pin_class`` / ``unpin_class``
    write or drop one ``class -> profile`` line in ``deebot_classes.json``;
``check_classes``
    resolve the current mapping for real and report what breaks.

They are thin: parsing lives in :mod:`discovery`, file writing in
:mod:`class_map`, resolution in :mod:`device_support`.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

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
    LOG_FILE,
    PROFILE_AUTO,
)
from .controller import EcovacsController
from .device_support import probe
from .discovery import scan_logs
from .profiles import PROFILES

_LOGGER = logging.getLogger(__name__)

SERVICE_PIN_CLASS = "pin_class"
SERVICE_UNPIN_CLASS = "unpin_class"
SERVICE_SCAN_UNKNOWN = "scan_unknown_classes"
SERVICE_CHECK_CLASSES = "check_classes"

#: Same shape the parser accepts, so a typo cannot reach the file.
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

CHECK_SCHEMA = vol.Schema(
    {vol.Optional(CONF_DEVICE_CLASS): cv.matches_regex(DEVICE_CLASS_PATTERN)}
)


async def _async_reload(hass: HomeAssistant) -> None:
    """Reload every entry so the mapping is applied immediately."""
    for entry in hass.config_entries.async_entries(DOMAIN):
        await hass.config_entries.async_reload(entry.entry_id)


async def _async_write_class_map(
    hass: HomeAssistant,
    mutate: Callable[..., Any],
    *args: str,
    hint: str,
) -> None:
    """Run one file mutation in the executor, turning failures into a service error.

    ``hint`` says what did *not* happen, because that is what the user needs to
    know before trying again.
    """
    path = hass.config.path(CLASS_MAP_FILE)
    try:
        await hass.async_add_executor_job(partial(mutate, path, *args))
    except (OSError, ValueError) as err:
        raise HomeAssistantError(
            f"Could not write {CLASS_MAP_FILE}: {err}. {hint}"
        ) from err


async def _async_pin_class(hass: HomeAssistant, call: ServiceCall) -> None:
    device_class: str = call.data[CONF_DEVICE_CLASS]
    profile: str = call.data[CONF_PROFILE]
    await _async_write_class_map(
        hass,
        set_class,
        device_class,
        profile,
        hint="Fix the file by hand and try again - nothing was overwritten.",
    )
    _LOGGER.info("Pinned %s to profile %s", device_class, profile)
    await _async_reload(hass)


async def _async_unpin_class(hass: HomeAssistant, call: ServiceCall) -> None:
    device_class: str = call.data[CONF_DEVICE_CLASS]
    await _async_write_class_map(
        hass,
        remove_class,
        device_class,
        hint="Nothing was changed.",
    )
    _LOGGER.info("Removed %s from %s", device_class, CLASS_MAP_FILE)
    await _async_reload(hass)


async def _async_scan_unknown(
    hass: HomeAssistant, call: ServiceCall
) -> ServiceResponse:
    found, used = await hass.async_add_executor_job(scan_logs, _log_candidates(hass))
    adopted = _adopted_classes(hass)
    return {
        "log": used[0] if used else LOG_FILE,
        "logs": used,
        "count": len(found),
        "classes": found,
        "already_adopted": [
            item["device_class"] for item in found if item["device_class"] in adopted
        ],
    }


def _log_candidates(hass: HomeAssistant) -> list[Path]:
    """Every file this process may be writing log lines to, most likely first.

    A file handler is the honest source: it is where our warnings actually go,
    whatever the filename. The default and rotated names come next, because
    after a restart the warning that names the class is in the older file.
    """
    paths: list[Path] = []
    for logger in (logging.getLogger(), logging.getLogger("homeassistant")):
        for handler in logger.handlers:
            if isinstance(handler, logging.FileHandler):
                paths.append(Path(handler.baseFilename))

    config_dir = Path(hass.config.config_dir)
    paths.append(config_dir / LOG_FILE)
    paths.extend(config_dir / f"{LOG_FILE}.{index}" for index in range(1, 4))

    unique: list[Path] = []
    seen: set[Path] = set()
    for path in paths:
        if path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


async def _async_check_classes(
    hass: HomeAssistant, call: ServiceCall
) -> ServiceResponse:
    """Resolve the mapping for real; the entry status alone proves nothing."""
    requested: str | None = call.data.get(CONF_DEVICE_CLASS)
    controllers = [
        entry.runtime_data
        for entry in hass.config_entries.async_entries(DOMAIN)
        if isinstance(entry.runtime_data, EcovacsController)
    ]
    support = controllers[0].support if controllers else None
    if support is None:
        raise HomeAssistantError("No Ecovacs Deebot config entry is loaded.")

    if requested:
        classes = [requested]
    else:
        classes = sorted(
            set(support.class_map.classes)
            | {device.api["class"] for entry in controllers for device in entry.adopted}
        )

    report = {
        device_class: await hass.async_add_executor_job(probe, device_class, support)
        for device_class in classes
    }
    return {
        "default_profile": support.default_profile,
        "adopt_unknown": support.adopt_unknown,
        "classes": report,
        "healthy": all(item["available"] for item in report.values()),
        "checked": len(report),
    }


def _adopted_classes(hass: HomeAssistant) -> set[str]:
    return {
        device.api["class"]
        for entry in hass.config_entries.async_entries(DOMAIN)
        if isinstance(entry.runtime_data, EcovacsController)
        for device in entry.runtime_data.adopted
    }


@callback
def async_setup_support_services(hass: HomeAssistant) -> None:
    """Register the services once per process."""
    if hass.services.has_service(DOMAIN, SERVICE_PIN_CLASS):
        return

    async def handle_pin(call: ServiceCall) -> None:
        await _async_pin_class(hass, call)

    async def handle_unpin(call: ServiceCall) -> None:
        await _async_unpin_class(hass, call)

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
