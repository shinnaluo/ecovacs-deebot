"""The catch-all finder that answers unknown device classes."""

from __future__ import annotations

import asyncio
import importlib

from conftest import PACKAGE

HARDWARE = "deebot_client.hardware"


def _finder():
    return importlib.import_module(f"{PACKAGE}.finder")


def _hardware():
    return importlib.import_module(f"{PACKAGE}.hardware")


def _library():
    return importlib.import_module(HARDWARE)


def _install(donor: str = "x9_pro_omni") -> None:
    hardware = _hardware()
    _finder().install(HARDWARE, lambda _class: hardware.device_info_for(donor))


def test_unknown_class_is_answered(fake_client):
    _install()

    module = importlib.import_module(f"{HARDWARE}.zzz999")

    assert module.get_device_info().capabilities["module"] == "ilt3k8"
    assert "zzz999" in _finder().intercepted()


def test_worked_end_to_end_through_the_library_loader(fake_client):
    """deebot-client's own resolver must see the synthesised module."""
    _install()

    info = asyncio.run(_library().get_static_device_info("abc123"))

    assert info is not None
    assert info.capabilities["module"] == "ilt3k8"


def test_real_modules_still_win(fake_client):
    _install()

    module = importlib.import_module(f"{HARDWARE}.mxse7w")

    assert module.__file__.endswith("mxse7w.py")
    assert "mxse7w" not in _finder().intercepted()


def test_install_is_idempotent(fake_client):
    finder = _finder()

    assert finder.install(HARDWARE, lambda _c: None) is True
    assert finder.install(HARDWARE, lambda _c: None) is False
    assert finder.is_installed()


def test_uninstall_restores_module_not_found(fake_client):
    finder = _finder()
    _install()
    assert finder.uninstall() is True

    try:
        importlib.import_module(f"{HARDWARE}.never999")
    except ModuleNotFoundError:
        pass
    else:  # pragma: no cover - regression guard
        raise AssertionError("finder still answers after uninstall")


def test_other_packages_are_untouched(fake_client):
    _install()

    try:
        importlib.import_module("some_other_package.deebot_client.hardware.zzz")
    except ModuleNotFoundError:
        pass
    else:  # pragma: no cover - regression guard
        raise AssertionError("finder leaked outside deebot_client.hardware")


def test_missing_donor_does_not_recurse(fake_client):
    """With the catch-all active, a donor that is not installed must fail clean.

    Regression guard: resolving a profile checked availability through
    sys.meta_path, so the finder reported the missing donor as present and
    ``get_device_info()`` called back into resolution until RecursionError.
    """
    _install()
    hardware = _hardware()

    try:
        hardware.register("a6hvwf", "x2_omni")  # e6ofmn is not in the stub
    except hardware.ProfileError as err:
        assert "x2_omni" in str(err)
    else:  # pragma: no cover - regression guard
        raise AssertionError("missing donor was accepted")
