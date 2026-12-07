"""Fixtures for the real-Home-Assistant tests.

These tests are the opposite of ``tests/``: instead of stubbing Home Assistant
out, they import the integration into a real core instance. That is the only
layer where "CI is green, the user's install dies on import" gets caught.

``pytest_homeassistant_custom_component`` is auto-loaded as a pytest plugin; it
brings the ``hass`` fixture and ``enable_custom_integrations``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from homeassistant.const import CONF_DEVICE_ID

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def repo_as_config_dir(hass, enable_custom_integrations, monkeypatch):
    """Make ``custom_components/`` of this repository the one HA loads.

    The plugin points ``config_dir`` at its own throwaway directory, which has no
    custom components in it; ``enable_custom_integrations`` has already dropped
    the cache, so changing the directory afterwards is enough.
    """
    monkeypatch.setattr(hass.config, "config_dir", str(REPO_ROOT))
    yield


@pytest.fixture(autouse=True)
def no_cloud_connection(monkeypatch):
    """Create entries without logging into Ecovacs.

    Entry setup opens MQTT/XMPP sockets. The config flow only needs to know that
    an entry was created, so the setup and unload hooks are replaced here rather
    than mocking a whole controller.
    """
    import custom_components.ecovacs_deebot as component

    async def _async_setup_entry(hass, entry) -> bool:
        entry.runtime_data = None
        return True

    async def _async_unload_entry(hass, entry) -> bool:
        return True

    monkeypatch.setattr(component, "async_setup_entry", _async_setup_entry)
    monkeypatch.setattr(component, "async_unload_entry", _async_unload_entry)
    yield


@pytest.fixture
def fake_login(monkeypatch) -> Callable[..., None]:
    """Skip the network part of the credentials step."""

    def _install() -> None:
        from custom_components.ecovacs_deebot import config_flow

        class _FakeAuthenticator:
            account_credentials = None

            async def teardown(self) -> None:
                return None

        async def _async_set_input(self, user_input):
            self._input = user_input
            # Mirrors get_client_device_id: an entry that already has one keeps
            # it, so reconfigure does not look like a new client to Ecovacs.
            self._device_id = user_input.get(CONF_DEVICE_ID, "TESTDEVICE01")
            self._authenticator = _FakeAuthenticator()
            return self._authenticator

        async def _validate_input(hass, user_input, device_id, authenticator):
            return {}

        monkeypatch.setattr(
            config_flow.EcovacsConfigFlow, "_async_set_input", _async_set_input
        )
        monkeypatch.setattr(config_flow, "_validate_input", _validate_input)

    return _install
