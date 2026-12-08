"""Test fixtures.

The component is normally imported by Home Assistant, which is not available in
a plain unit-test run. We load only the Home Assistant-free layers
(``const``/``profiles``/``class_map``/``discovery``/``device_support``) under a
synthetic package so their relative imports resolve.

``deebot_client`` is replaced by a stub that keeps the shapes we depend on:
``deebot_client.models`` dataclasses, the ``LifeSpan``/``StationAction`` members
referenced by ``const``, and donor hardware modules with ``get_device_info()``.
The stub has to exist *before* the component is imported, because ``const``
imports from it at module level.
"""

from __future__ import annotations

import importlib
from pathlib import Path
import sys
import types

import pytest

COMPONENT_DIR = (
    Path(__file__).resolve().parents[1] / "custom_components" / "ecovacs_deebot"
)
PACKAGE = "ecovacs_deebot_under_test"
MODULES = (
    "const",
    "profiles",
    "class_map",
    "discovery",
    "device_support",
    "official",
    "attributes",
)
DONORS = {"ilt3k8", "mxse7w"}

MODELS = '''\
"""Stub of deebot_client.models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ApiDeviceInfo = dict[str, Any]


@dataclass(frozen=True)
class StaticDeviceInfo:
    data_type: str
    capabilities: Any


@dataclass(frozen=True)
class DeviceInfo:
    api: dict[str, Any]
    static: StaticDeviceInfo
'''

AUTO_MEMBERS = '''\
"""Stub enum: any attribute resolves, so const can list every member."""

from __future__ import annotations


class _Members:
    def __getattr__(self, name: str) -> str:
        return name.lower()


{name} = _Members()
'''

DONOR = '''\
"""Stub donor module."""

from __future__ import annotations

from dataclasses import dataclass

from deebot_client.models import StaticDeviceInfo


@dataclass(frozen=True)
class Capabilities:
    module: str = "{module}"
    device_type: str = "vacuum"


def get_device_info():
    return StaticDeviceInfo("json", Capabilities())
'''


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _install_stub(root: Path) -> None:
    """Create a fake ``deebot_client`` package with donor hardware modules."""
    _write(root / "deebot_client" / "__init__.py", "")
    _write(root / "deebot_client" / "models.py", MODELS)
    _write(
        root / "deebot_client" / "commands.py",
        AUTO_MEMBERS.format(name="StationAction"),
    )
    _write(root / "deebot_client" / "events.py", AUTO_MEMBERS.format(name="LifeSpan"))
    _write(root / "deebot_client" / "hardware" / "__init__.py", "")
    for module in DONORS:
        _write(
            root / "deebot_client" / "hardware" / f"{module}.py",
            DONOR.format(module=module),
        )


@pytest.fixture
def component(tmp_path, monkeypatch):
    """Import the Home Assistant-free layers of the component."""
    _install_stub(tmp_path / "stub_site")
    for key in [key for key in sys.modules if key.startswith("deebot_client")]:
        del sys.modules[key]
    monkeypatch.syspath_prepend(str(tmp_path / "stub_site"))
    importlib.invalidate_caches()

    package = types.ModuleType(PACKAGE)
    package.__path__ = [str(COMPONENT_DIR)]
    sys.modules[PACKAGE] = package

    for name in MODULES:
        importlib.import_module(f"{PACKAGE}.{name}")

    support = sys.modules[f"{PACKAGE}.device_support"]
    support._INFO_CACHE.clear()

    yield package

    support._INFO_CACHE.clear()
    sys.modules.pop(f"{PACKAGE}.device_support", None)


@pytest.fixture
def fake_client(component):
    """The stubbed ``deebot_client.hardware`` package."""
    return importlib.import_module("deebot_client.hardware")
