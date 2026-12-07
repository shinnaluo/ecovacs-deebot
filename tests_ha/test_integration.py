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
from homeassistant.const import CONF_COUNTRY, CONF_PASSWORD, CONF_USERNAME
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
