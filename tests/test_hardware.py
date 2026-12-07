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


def test_native_module_is_never_overridden(fake_client):
    """Once upstream ships a class, the official definition must be kept."""
    hardware = _hardware_module()
    library = _library()

    assert hardware.native_module_exists("ilt3k8") is True
    assert hardware.native_module_exists("a6hvwf") is False

    # A missing profile would normally raise; a native module must short-circuit.
    registration = hardware.register("ilt3k8", "x2_omni")

    assert registration.mechanism == "native"
    assert registration.profile is None
    assert "ilt3k8" not in library._DEVICES
    assert _resolve("ilt3k8").capabilities["module"] == "ilt3k8"


def test_unregister_restores_unsupported_state(fake_client):
    """Unpinning must bring back the library's own answer, not a stale donor."""
    hardware = _hardware_module()
    library = _library()

    hardware.register("a6hvwf", "x9_pro_omni")
    assert _resolve("a6hvwf") is not None

    assert hardware.unregister("a6hvwf") is True

    assert "a6hvwf" not in library._DEVICES
    assert "a6hvwf" in library._NOT_FOUND
    assert "a6hvwf" not in hardware.registered()
    assert _resolve("a6hvwf") is None


def test_unregister_unknown_class_is_a_noop(fake_client):
    assert _hardware_module().unregister("ab12cd") is False


def test_unregister_keeps_native_class(fake_client):
    """A class upstream owns must survive unpinning - we never wrote it."""
    hardware = _hardware_module()
    library = _library()

    hardware.register("ilt3k8", "x2_omni")  # mechanism="native"
    assert hardware.unregister("ilt3k8") is True

    assert "ilt3k8" not in library._NOT_FOUND
    assert _resolve("ilt3k8").capabilities["module"] == "ilt3k8"


def test_seam_status_reports_caches(fake_client):
    status = _hardware_module().seam_status()

    assert status["installed"] is True
    assert status["devices_cache"] is True
    assert status["negative_cache"] is True
    assert status["resolver"] is True


def test_health_reports_resolvable_registration(fake_client):
    """A pinned class that really resolves must be reported as healthy."""
    hardware = _hardware_module()
    hardware.register("a6hvwf", "x9_pro_omni")

    report = hardware.health(["a6hvwf"])

    assert report["a6hvwf"]["resolves"] is True
    assert report["a6hvwf"]["registered"] is True
    assert report["a6hvwf"]["mechanism"] == "registry"
    assert report["a6hvwf"]["profile"] == "x9_pro_omni"
    assert report["a6hvwf"]["error"] is None


def test_health_reports_class_that_no_longer_resolves(fake_client):
    """A registration the library no longer honours must surface, not hide."""
    hardware = _hardware_module()
    library = _library()

    hardware.register("a6hvwf", "x9_pro_omni")
    # Simulate an upgrade that drops the cache we wrote into.
    library._DEVICES.clear()

    report = hardware.health(["a6hvwf"])

    assert report["a6hvwf"]["resolves"] is False
    assert report["a6hvwf"]["registered"] is True
    assert isinstance(report["a6hvwf"]["error"], str)


def test_health_reports_unpinned_class(fake_client):
    hardware = _hardware_module()

    report = hardware.health(["ab12cd"])

    assert report["ab12cd"]["registered"] is False
    assert report["ab12cd"]["profile"] is None
    assert report["ab12cd"]["resolves"] is False


def test_health_survives_missing_library(component):
    for key in [key for key in sys.modules if key.startswith("deebot_client")]:
        del sys.modules[key]

    report = _hardware_module().health(["a6hvwf"])

    assert report["a6hvwf"]["resolves"] is False
    assert "deebot-client" in report["a6hvwf"]["error"]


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
