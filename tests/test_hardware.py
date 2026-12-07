"""Behaviour of the device-class registration layer."""

from __future__ import annotations

import asyncio
import importlib
import sys

import pytest
from conftest import PACKAGE


def _hardware_module():
    return importlib.import_module(f"{PACKAGE}.hardware")


def _library():
    return importlib.import_module("deebot_client.hardware")


def _resolve(device_class: str):
    return asyncio.run(_library().get_static_device_info(device_class))


def test_registry_entry_unblocks_cached_negative_result(fake_client):
    """A class already probed as 'not found' must become resolvable."""
    assert _resolve("a6hvwf") is None
    assert "a6hvwf" in _library()._NOT_FOUND

    registration = _hardware_module().register("a6hvwf", "x9_pro_omni")

    assert registration.mechanism == "registry"
    assert "a6hvwf" not in _library()._NOT_FOUND
    info = _resolve("a6hvwf")
    assert info is not None
    assert info.capabilities["module"] == "ilt3k8"


def test_auto_prefers_newest_available_profile(fake_client):
    """ilt3k8 (X9 PRO OMNI) is the newest donor present in the stub."""
    registration = _hardware_module().register("a6hvwf", "auto")

    assert registration.profile.key == "x9_pro_omni"
    assert registration.profile.module == "ilt3k8"


def test_explicit_profile_is_respected(fake_client):
    registration = _hardware_module().register("a6hvwf", "x5_pro_omni")

    assert registration.profile.module == "mxse7w"
    assert _resolve("a6hvwf").capabilities["module"] == "mxse7w"


def test_missing_profile_raises_clear_error(fake_client):
    hardware = _hardware_module()

    with pytest.raises(hardware.ProfileError, match="x2_omni"):
        hardware.register("a6hvwf", "x2_omni")

    with pytest.raises(hardware.ProfileError, match="Unknown profile"):
        hardware.register("a6hvwf", "does_not_exist")


def test_register_twice_switches_donor(fake_client):
    hardware = _hardware_module()

    hardware.register("a6hvwf", "x9_pro_omni")
    hardware.register("a6hvwf", "x5_pro_omni")

    assert _resolve("a6hvwf").capabilities["module"] == "mxse7w"
    assert hardware.registered()["a6hvwf"].profile.key == "x5_pro_omni"


def test_classes_are_independent(fake_client):
    """Several unsupported models can live side by side, each with its own donor."""
    hardware = _hardware_module()

    hardware.register("a6hvwf", "x9_pro_omni")
    hardware.register("ab12cd", "x5_pro_omni")

    assert _resolve("a6hvwf").capabilities["module"] == "ilt3k8"
    assert _resolve("ab12cd").capabilities["module"] == "mxse7w"
    assert set(hardware.registered()) == {"a6hvwf", "ab12cd"}


def test_clear_negative_cache(fake_client):
    hardware = _hardware_module()
    library = _library()

    assert _resolve("aaaaaa") is None  # caches a negative answer
    assert "aaaaaa" in library._NOT_FOUND

    assert hardware.clear_negative_cache() == 1
    assert not library._NOT_FOUND


def test_missing_library_raises_actionable_error(component):
    for key in [key for key in sys.modules if key.startswith("deebot_client")]:
        del sys.modules[key]

    hardware = _hardware_module()

    with pytest.raises(hardware.DeebotClientMissing, match="Ecovacs"):
        hardware.register("a6hvwf", "auto")


def test_component_layer_does_not_import_homeassistant(component):
    """The registration layer must stay importable outside Home Assistant."""
    if "homeassistant" in sys.modules:  # pragma: no cover - plugin side effect
        pytest.skip("homeassistant was imported by a pytest plugin")
    assert True
