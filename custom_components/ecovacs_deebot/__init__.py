"""Ecovacs Deebot - a self-contained Ecovacs integration.

The upstream ``ecovacs`` component only talks to models ``deebot-client``
already knows. This integration is a copy of that component with one addition:
a robot the library does not recognise is served from a borrowed capability
table instead of being dropped (see :mod:`device_support`).

Keeping the controller means the borrowing happens in the open - the library is
never patched, and a robot that stops working says why.
"""

from __future__ import annotations

import logging
from pathlib import Path

from sucks import VacBot

from homeassistant.const import CONF_DEVICE_ID, EVENT_HOMEASSISTANT_STARTED, Platform
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from .class_map import load_class_map
from .const import (
    CLASS_MAP_FILE,
    CONF_ADOPT_UNKNOWN,
    CONF_DEVICE_CLASS,
    CONF_PROFILE,
    DOMAIN,
    ISSUE_ADOPTED_PREFIX,
    ISSUE_CLASS_MAP_INVALID,
    ISSUE_OFFICIAL_CONFLICT,
    ISSUE_REFUSED_PREFIX,
    PROFILE_AUTO,
    UI_JS_FILE,
    UI_JS_URL,
)
from .controller import EcovacsConfigEntry, EcovacsController
from .device_support import ModelSupport
from .official import OFFICIAL_DOMAIN, conflicting_accounts
from .repairs import async_create_fix_flow as async_create_fix_flow
from .services import async_setup_services
from .support_services import async_setup_support_services
from .util import get_client_device_id

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.EVENT,
    Platform.IMAGE,
    Platform.LAWN_MOWER,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.VACUUM,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the component."""
    async_setup_services(hass)
    async_setup_support_services(hass)
    await _async_setup_dialog_patch(hass)
    return True


async def _async_setup_dialog_patch(hass: HomeAssistant) -> None:
    """Register the layout patch for the vacuum dialog, retrying if needed.

    Registration is deliberately soft: ``frontend`` is not declared as a
    manifest dependency, because Headless installs and the test harness ship
    Home Assistant without the compiled frontend package, and a missing
    dependency there would fail the whole integration. Registering nothing is
    the correct outcome in that case - the dialog just keeps its stock layout.
    """
    if await _async_register_dialog_patch(hass):
        return
    if not hass.is_running:
        # Setup can outrun the frontend during a fresh boot; try again once.
        async def _retry(_event: Event) -> None:
            await _async_register_dialog_patch(hass)

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _retry)


async def _async_register_dialog_patch(hass: HomeAssistant) -> bool:
    """Serve and load the small layout patch for the vacuum dialog.

    The vacuum more-info header draws a 36px state line directly above the
    "last changed" line, and pins the battery to that line's right edge. With
    Chinese state names the glyphs fill the condensed line box and collide
    with the time below; on some widths the battery lands on the time too.
    The fix is a stylesheet we add to that component's shadow root, so it
    lives in this repository and touches no upstream code.
    """
    try:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.components.http import StaticPathConfig
    except ImportError:  # pragma: no cover - no frontend package at all
        _LOGGER.debug("frontend unavailable, skipping the dialog patch")
        return False

    if getattr(hass, "http", None) is None:
        return False

    asset = Path(__file__).with_name("frontend") / UI_JS_FILE
    if not asset.is_file():
        _LOGGER.warning("dialog patch asset is missing: %s", asset)
        return False

    try:
        await hass.http.async_register_static_paths(
            [StaticPathConfig(UI_JS_URL, str(asset), False)]
        )
    except Exception:  # noqa: BLE001 - the path may already exist in-process
        _LOGGER.debug("static path %s is already registered", UI_JS_URL)

    try:
        add_extra_js_url(hass, UI_JS_URL)
    except KeyError:
        # ``frontend`` has not finished setting up; the caller retries.
        _LOGGER.debug("frontend is not ready, will retry the dialog patch")
        return False
    return True


async def async_support_for(
    hass: HomeAssistant, entry: EcovacsConfigEntry
) -> ModelSupport:
    """Build the model-support settings from the file and the entry options."""
    class_map = await hass.async_add_executor_job(
        load_class_map, hass.config.path(CLASS_MAP_FILE)
    )
    for problem in class_map.errors:
        _LOGGER.error("%s: %s", CLASS_MAP_FILE, problem)

    options = entry.options
    return ModelSupport(
        default_profile=(
            options.get(CONF_PROFILE) or class_map.default or PROFILE_AUTO
        ),
        adopt_unknown=bool(options.get(CONF_ADOPT_UNKNOWN, True)),
        class_map=class_map,
    )


async def async_sync_issues(hass: HomeAssistant) -> None:
    """Report every borrowed or refused device in the repair UI.

    A warning in the log is invisible in practice. These entries are the only
    place a user finds out that a robot runs on borrowed capabilities, and they
    clear themselves: fix the class mapping and the entry disappears.
    """
    adopted: dict[str, str] = {}
    refused: dict[str, list[str]] = {}
    invalid: list[str] = []

    for entry in hass.config_entries.async_entries(DOMAIN):
        controller = entry.runtime_data
        if not isinstance(controller, EcovacsController):
            continue
        support = controller.support
        for device in controller.adopted:
            adopted[device.api["class"]] = support.profile_for(device.api["class"])
        for device, reason in controller.skipped:
            refused.setdefault(str(device.get("class") or "unknown"), []).append(reason)
        invalid.extend(support.class_map.errors)

    for device_class, profile in adopted.items():
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"{ISSUE_ADOPTED_PREFIX}{device_class}",
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="model_adopted",
            translation_placeholders={
                "device_class": device_class,
                "profile": profile,
                "file": CLASS_MAP_FILE,
            },
        )
    for device_class, reasons in refused.items():
        if device_class in adopted:
            continue
        detail = "; ".join(dict.fromkeys(reasons))
        ir.async_create_issue(
            hass,
            DOMAIN,
            f"{ISSUE_REFUSED_PREFIX}{device_class}",
            is_fixable=True,
            severity=ir.IssueSeverity.WARNING,
            translation_key="model_refused",
            translation_placeholders={
                "device_class": device_class,
                "detail": detail,
                "file": CLASS_MAP_FILE,
            },
            # The fix flow shows the reason: a fixable issue has no card body.
            data={CONF_DEVICE_CLASS: device_class, "detail": detail},
        )

    if invalid:
        ir.async_create_issue(
            hass,
            DOMAIN,
            ISSUE_CLASS_MAP_INVALID,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="class_map_invalid",
            translation_placeholders={
                "file": CLASS_MAP_FILE,
                "detail": "\n".join(dict.fromkeys(invalid)),
            },
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_CLASS_MAP_INVALID)

    _async_delete_stale_issues(hass, set(adopted), set(refused))
    _async_sync_official_conflict(hass)


def _async_sync_official_conflict(hass: HomeAssistant) -> None:
    """Warn when the core component runs on the same account.

    Both integrations log in, so the robots show up twice and the statistics
    split. The entry is a warning, not a blocker: someone migrating is allowed
    to have both for a few minutes.
    """
    accounts = conflicting_accounts(
        hass.config_entries.async_entries(DOMAIN),
        hass.config_entries.async_entries(OFFICIAL_DOMAIN),
    )
    if not accounts:
        ir.async_delete_issue(hass, DOMAIN, ISSUE_OFFICIAL_CONFLICT)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        ISSUE_OFFICIAL_CONFLICT,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="official_conflict",
        translation_placeholders={"accounts": ", ".join(accounts)},
    )


def _async_delete_stale_issues(
    hass: HomeAssistant, adopted: set[str], refused: set[str]
) -> None:
    """Drop entries for classes that disappeared or got resolved."""
    registry = ir.async_get(hass)
    alive = {ISSUE_ADOPTED_PREFIX: adopted, ISSUE_REFUSED_PREFIX: refused}
    for domain, issue_id in list(registry.issues):
        if domain != DOMAIN:
            continue
        for prefix, classes in alive.items():
            if not issue_id.startswith(prefix):
                continue
            if issue_id.removeprefix(prefix) not in classes:
                ir.async_delete_issue(hass, DOMAIN, issue_id)
                break


async def async_setup_entry(hass: HomeAssistant, entry: EcovacsConfigEntry) -> None:
    """Set up this integration using UI."""
    support = await async_support_for(hass, entry)
    controller = EcovacsController(hass, entry, support)

    entry.async_on_unload(controller.teardown)

    await controller.initialize()

    entry.runtime_data = controller

    async def _async_wait_connect(device: VacBot) -> None:
        await hass.async_add_executor_job(device.connect_and_wait_until_ready)

    for device in controller.legacy_devices:
        entry.async_create_background_task(
            hass=hass,
            target=_async_wait_connect(device),
            name=f"{entry.title}_wait_connect_{device.vacuum['did']}",
        )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await async_sync_issues(hass)


async def async_unload_entry(hass: HomeAssistant, entry: EcovacsConfigEntry) -> None:
    """Unload config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def async_migrate_entry(hass: HomeAssistant, entry: EcovacsConfigEntry) -> bool:
    """Migrate an old entry."""
    if entry.version == 1 and entry.minor_version < 2:
        # Persist the client device ID, which was generated on every start before
        device_id = get_client_device_id(hass, False, entry.data)
        hass.config_entries.async_update_entry(
            entry,
            data=entry.data | {CONF_DEVICE_ID: device_id},
            minor_version=2,
        )
    return True
