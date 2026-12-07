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

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from . import finder
from .class_map import ClassMap, load_class_map
from .const import (
    CLASS_MAP_FILE,
    CONF_AUTO_UNKNOWN,
    CONF_DEVICE_CLASS,
    CONF_PROFILE,
    DEFAULT_DEVICE_CLASS,
    DOCUMENTATION_URL,
    DOMAIN,
    PROFILE_AUTO,
)
from .hardware import (
    HARDWARE_PACKAGE,
    Registration,
    clear_negative_cache,
    device_info_for,
    health,
    register,
    registered,
)
from .services import async_reload_ecovacs, async_setup_services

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
    hass.data.setdefault(DOMAIN, {})["pinned"] = set(class_map.classes)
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


async def _async_apply_catch_all(
    hass: HomeAssistant,
    class_map: ClassMap,
    *,
    skip_entry_id: str | None = None,
) -> None:
    """Enable or disable the unknown-class finder according to configuration."""
    default_profile = class_map.default
    enabled = default_profile is not None

    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.entry_id == skip_entry_id:
            continue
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


def _pinned_classes(hass: HomeAssistant, class_map: ClassMap) -> set[str]:
    """Classes the user has already mapped explicitly."""
    pinned = set(class_map.classes)
    for entry in hass.config_entries.async_entries(DOMAIN):
        device_class, _profile, _auto = _entry_settings(entry)
        pinned.add(device_class)
    return pinned


async def _async_check_classes(
    hass: HomeAssistant, device_classes: list[str]
) -> dict[str, dict]:
    """Resolve each registered class and turn failures into repairs.

    Registration is bookkeeping; resolution is the thing that decides whether
    entities appear. If a future deebot-client stops reading the cache we patch,
    the robot silently vanishes - so the failure gets a repair entry instead of
    only a log line.
    """
    report: dict[str, dict] = await hass.async_add_executor_job(
        health, list(device_classes)
    )

    for device_class, item in report.items():
        issue_id = f"not_resolving_{device_class}"
        if item["resolves"]:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
            continue

        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="class_not_resolving",
            translation_placeholders={
                "device_class": device_class,
                "profile": item["profile"] or PROFILE_AUTO,
                "detail": item["error"] or "unknown error",
            },
            learn_more_url=DOCUMENTATION_URL,
        )

    return report


async def _async_sync_issues(hass: HomeAssistant, class_map: ClassMap) -> None:
    """Turn "a class was silently taken over" into a visible repair.

    A repair is the one place users actually look; a warning in the log is not.
    Everything here is idempotent and self-clearing: as soon as the class is
    listed in ``deebot_classes.json`` (or in an entry), its repair disappears.
    """
    for device_class in finder.intercepted():
        issue_id = f"unknown_class_{device_class}"
        if device_class in _pinned_classes(hass, class_map):
            ir.async_delete_issue(hass, DOMAIN, issue_id)
            continue

        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="unknown_class",
            translation_placeholders={
                "device_class": device_class,
                "file": CLASS_MAP_FILE,
            },
            learn_more_url=DOCUMENTATION_URL,
        )

    if class_map.errors:
        ir.async_create_issue(
            hass,
            DOMAIN,
            "class_map_invalid",
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="class_map_invalid",
            translation_placeholders={
                "file": CLASS_MAP_FILE,
                "detail": "\n".join(class_map.errors[:3]),
            },
            learn_more_url=DOCUMENTATION_URL,
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, "class_map_invalid")

    # Upstream caught up: say so, instead of quietly doing nothing forever.
    for device_class, registration in registered().items():
        issue_id = f"native_support_{device_class}"
        if registration.mechanism != "native":
            ir.async_delete_issue(hass, DOMAIN, issue_id)
            continue

        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="native_support",
            translation_placeholders={"device_class": device_class},
            learn_more_url=DOCUMENTATION_URL,
        )

    await _async_check_classes(hass, sorted(registered()))


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register configured classes as early as possible."""
    async_setup_services(hass)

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
    await async_reload_ecovacs(hass)
    await _async_sync_issues(hass, class_map)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: DeebotModelSupportConfigEntry
) -> bool:
    """Keep the registration, but stop taking over classes if nobody asks for it.

    The entry itself is excluded from the decision: Home Assistant calls unload
    before removing it, so counting it would leave the catch-all installed
    forever after the last entry is deleted.
    """
    class_map = await _async_class_map(hass)
    await _async_apply_catch_all(hass, class_map, skip_entry_id=entry.entry_id)
    return True
