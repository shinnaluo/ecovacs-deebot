"""Test fixtures.

The component is normally imported by Home Assistant, which is not available in
a plain unit-test run. We therefore load ``const``/``profiles``/``hardware`` and
friends under a synthetic package so their relative imports resolve without
pulling in ``homeassistant`` - the very point of keeping that layer HA-free.

``deebot-client`` is replaced by a stub that mirrors the real loader
(deebot_client/hardware/__init__.py, 18.x) including its private caches.
"""

from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path

import pytest

COMPONENT_DIR = (
    Path(__file__).resolve().parents[1] / "custom_components" / "deebot_model_support"
)
PACKAGE = "x11pro_under_test"

HARDWARE_INIT = '''\
"""Stub of deebot_client.hardware (real loader, minus logging)."""

from __future__ import annotations

import asyncio
import importlib

_DEVICES: dict[str, object] = {}
_NOT_FOUND: set[str] = set()


async def get_static_device_info(class_):
    if device := _DEVICES.get(class_):
        return device
    if class_ in _NOT_FOUND:
        return None
    try:
        module = await asyncio.to_thread(
            importlib.import_module, f"{__package__}.{class_}"
        )
    except ModuleNotFoundError:
        _NOT_FOUND.add(class_)
        return None
    device = module.get_device_info()
    _DEVICES[class_] = device
    return device
'''

DONOR = '''\
"""Stub donor module."""

from dataclasses import dataclass


@dataclass(frozen=True)
class StaticDeviceInfo:
    data_type: str
    capabilities: dict


def get_device_info():
    return StaticDeviceInfo("json", {{"module": "{module}"}})
'''


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


@pytest.fixture
def component():
    """Import the HA-free layers of the component."""
    if PACKAGE in sys.modules:
        return sys.modules[PACKAGE]

    package = types.ModuleType(PACKAGE)
    package.__path__ = [str(COMPONENT_DIR)]
    sys.modules[PACKAGE] = package

    for name in ("const", "profiles", "hardware", "class_map", "finder", "discovery"):
        importlib.import_module(f"{PACKAGE}.{name}")
    return package


@pytest.fixture
def fake_client(tmp_path, monkeypatch, component):
    """Install a stub ``deebot_client`` with the given donor modules."""
    modules = {"ilt3k8", "mxse7w"}

    root = tmp_path / "stub_site"
    _write(root / "deebot_client" / "__init__.py", "")
    _write(root / "deebot_client" / "hardware" / "__init__.py", HARDWARE_INIT)
    for module in modules:
        _write(
            root / "deebot_client" / "hardware" / f"{module}.py",
            DONOR.format(module=module),
        )

    for key in [key for key in sys.modules if key.startswith("deebot_client")]:
        del sys.modules[key]

    monkeypatch.syspath_prepend(str(root))
    importlib.invalidate_caches()

    # Registrations are process state; start every test from a clean slate.
    hardware = sys.modules[f"{PACKAGE}.hardware"]
    hardware._REGISTERED.clear()

    yield importlib.import_module("deebot_client.hardware")

    hardware._REGISTERED.clear()
    finder = sys.modules.get(f"{PACKAGE}.finder")
    if finder is not None:
        finder.uninstall()

    for key in [key for key in sys.modules if key.startswith("deebot_client")]:
        del sys.modules[key]
