"""Does the integration survive contact with a real Home Assistant?

Three things are checked, and each of them has already broken once:

* every platform module imports (2.0.1 shipped an ``ImportError`` that only
  appeared when the sensor platform was loaded inside core);
* the credentials step shows the form and creates an entry;
* the credentials step refuses an account the built-in ``ecovacs`` component is
  already using (2.3.0).

Plus the repair button, because a fix flow that cannot write is worse than no
button at all.
"""

from __future__ import annotations

import importlib
import json

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant import config_entries, loader
from homeassistant.const import (
    CONF_COUNTRY,
    CONF_DEVICE_ID,
    CONF_PASSWORD,
    CONF_USERNAME,
)
from homeassistant.data_entry_flow import FlowResultType

DOMAIN = "ecovacs_deebot"
OFFICIAL_DOMAIN = "ecovacs"

CREDENTIALS = {
    CONF_USERNAME: "a@example.com",
    CONF_PASSWORD: "not-a-real-password",
    CONF_COUNTRY: "DE",
}


async def test_every_platform_module_imports(hass):
    """Importing a platform is what blows up on a fresh core, not setup."""
    from custom_components.ecovacs_deebot import PLATFORMS

    assert PLATFORMS, "the platform list disappeared"
    for platform in PLATFORMS:
        importlib.import_module(f"custom_components.ecovacs_deebot.{platform.value}")


async def test_manifest_is_loadable(hass):
    """A domain the loader cannot resolve fails long before any code runs."""
    integration = await loader.async_get_integration(hass, DOMAIN)
    assert integration.domain == DOMAIN
    assert integration.config_flow


async def test_user_step_shows_the_credentials_form(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "auth"


async def test_credentials_step_creates_the_entry(hass, fake_login):
    fake_login()
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == CREDENTIALS[CONF_USERNAME]
    assert result["data"][CONF_USERNAME] == CREDENTIALS[CONF_USERNAME]


async def test_same_account_as_the_core_integration_aborts(hass, fake_login):
    """Adding both would double every entity; refuse at the door."""
    MockConfigEntry(
        domain=OFFICIAL_DOMAIN,
        title="A@Example.com",
        data={CONF_USERNAME: "A@Example.com"},
        entry_id="01JCOREDEEBOT0000000000000",
    ).add_to_hass(hass)
    fake_login()

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "official_in_use"
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_a_different_account_is_allowed(hass, fake_login):
    MockConfigEntry(
        domain=OFFICIAL_DOMAIN,
        title="other@example.com",
        data={CONF_USERNAME: "other@example.com"},
        entry_id="01JCOREDEEBOT0000000000001",
    ).add_to_hass(hass)
    fake_login()

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_a_disabled_core_entry_is_not_a_conflict(hass, fake_login):
    MockConfigEntry(
        domain=OFFICIAL_DOMAIN,
        title=CREDENTIALS[CONF_USERNAME],
        data={CONF_USERNAME: CREDENTIALS[CONF_USERNAME]},
        entry_id="01JCOREDEEBOT0000000000002",
        disabled_by=config_entries.ConfigEntryDisabler.USER,
    ).add_to_hass(hass)
    fake_login()

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], CREDENTIALS
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_the_repair_flow_writes_the_class_map(hass, monkeypatch, tmp_path):
    """The Fix button has to actually write the file it promises to write."""
    from custom_components.ecovacs_deebot import repairs
    from custom_components.ecovacs_deebot.const import CLASS_MAP_FILE

    monkeypatch.setattr(hass.config, "config_dir", str(tmp_path))
    reloaded: list[str] = []

    async def _async_reload_entries(self) -> None:
        reloaded.append("reloaded")

    monkeypatch.setattr(
        repairs.AdoptModelFixFlow, "_async_reload_entries", _async_reload_entries
    )

    flow = await repairs.async_create_fix_flow(
        hass,
        "model_refused_ab12cd",
        {"device_class": "ab12cd", "detail": "looks like a lawn mower"},
    )
    flow.hass = hass
    flow.flow_id = "test-repair"
    flow.context = {}

    form = await flow.async_step_init()
    assert form["type"] is FlowResultType.FORM
    assert form["step_id"] == "init"

    result = await flow.async_step_init({"profile": "auto"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert reloaded, "the new mapping has to be applied without a restart"

    written = json.loads((tmp_path / CLASS_MAP_FILE).read_text(encoding="utf-8"))
    assert written == {"ab12cd": "auto"}


async def test_the_repair_flow_reports_an_unwritable_file(hass, monkeypatch, tmp_path):
    """Never replace a file we cannot parse - say so and leave it alone."""
    from custom_components.ecovacs_deebot import repairs

    monkeypatch.setattr(hass.config, "config_dir", str(tmp_path))
    (tmp_path / "deebot_classes.json").write_text("not json", encoding="utf-8")

    flow = await repairs.async_create_fix_flow(
        hass,
        "model_refused_ab12cd",
        {"device_class": "ab12cd", "detail": "looks like a lawn mower"},
    )
    flow.hass = hass
    flow.flow_id = "test-repair"
    flow.context = {}

    result = await flow.async_step_init({"profile": "auto"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "cannot_write"
    assert (tmp_path / "deebot_classes.json").read_text(encoding="utf-8") == "not json"


def _existing_entry(hass) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=CREDENTIALS[CONF_USERNAME],
        data={**CREDENTIALS, CONF_DEVICE_ID: "KEEPME01"},
        entry_id="01JRECONFIGURE000000000000",
    )
    entry.add_to_hass(hass)
    return entry


async def test_reconfigure_shows_the_form(hass, fake_login):
    fake_login()
    entry = _existing_entry(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"


async def test_reconfigure_updates_the_same_entry(hass, fake_login, monkeypatch):
    """The point is keeping the entry: entities, history and automations."""
    fake_login()
    entry = _existing_entry(hass)
    reloads: list[str] = []

    async def _async_reload(hass_arg, entry_id) -> None:
        reloads.append(entry_id)

    def _async_schedule_reload(entry_id) -> None:
        reloads.append(entry_id)

    monkeypatch.setattr(hass.config_entries, "async_reload", _async_reload)
    monkeypatch.setattr(
        hass.config_entries, "async_schedule_reload", _async_schedule_reload
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_USERNAME: CREDENTIALS[CONF_USERNAME],
            CONF_PASSWORD: "",
            CONF_COUNTRY: "US",
        },
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1, "reconfigure must not create a second entry"
    assert entries[0].entry_id == entry.entry_id
    assert entries[0].data[CONF_COUNTRY] == "US"
    # A blank password keeps the working one; the device id is preserved so
    # Ecovacs does not ask for a verification code again.
    assert entries[0].data[CONF_PASSWORD] == CREDENTIALS[CONF_PASSWORD]
    assert entries[0].data[CONF_DEVICE_ID] == "KEEPME01"
    assert reloads == [entry.entry_id]


async def test_reconfigure_refuses_a_username_another_entry_owns(hass, fake_login):
    fake_login()
    _existing_entry(hass)
    other = MockConfigEntry(
        domain=DOMAIN,
        title="second@example.com",
        data={**CREDENTIALS, CONF_USERNAME: "second@example.com"},
        entry_id="01JRECONFIGURE000000000001",
    )
    other.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": other.entry_id,
        },
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_USERNAME: CREDENTIALS[CONF_USERNAME],
            CONF_PASSWORD: "",
            CONF_COUNTRY: "DE",
        },
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_scan_reads_the_log_and_reports_the_file(hass, monkeypatch, tmp_path):
    """The service once only knew one hard-coded filename."""
    from custom_components.ecovacs_deebot import async_setup

    monkeypatch.setattr(hass.config, "config_dir", str(tmp_path))
    line = (
        "2026-12-07 10:11:12.345 WARNING (MainThread) "
        "[homeassistant.components.ecovacs_deebot.controller] "
        'Device "X11 Pro Omni" not supported: '
        "{'did': 'did-1', 'class': 'a6hvwf'}"
    )
    (tmp_path / "homeassistant.log.1").write_text(line + "\n", encoding="utf-8")

    assert await async_setup(hass, {})

    response = await hass.services.async_call(
        DOMAIN,
        "scan_unknown_classes",
        {},
        blocking=True,
        return_response=True,
    )

    assert response["count"] == 1
    assert response["classes"][0]["device_class"] == "a6hvwf"
    assert response["logs"] == ["homeassistant.log.1"]
