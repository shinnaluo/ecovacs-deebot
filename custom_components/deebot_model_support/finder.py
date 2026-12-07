"""Take over device classes the library does not know yet.

``deebot-client`` resolves a class by importing ``deebot_client.hardware.<class>``.
Instead of enumerating every class up front, this module installs a meta path
finder that answers *any* unknown class inside that package with a synthesised
module whose ``get_device_info()`` returns the configured donor capabilities.

That is what makes the integration generic: a newly bought model works without
adding an entry, as long as one switch is on. The cost is honest to state - the
capabilities are borrowed from a similar model, so a device that is not a vacuum
will get vacuum entities too. Hence it is opt-in, and every intercepted class is
logged so it can be pinned to a profile later.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from importlib.abc import Loader, MetaPathFinder
from importlib.machinery import ModuleSpec, PathFinder
from importlib.util import spec_from_loader
from typing import Any

_LOGGER = logging.getLogger(__name__)

#: ``provider(device_class)`` returns the ``StaticDeviceInfo`` to expose.
Provider = Callable[[str], Any]

_SEEN: set[str] = set()
_INSTALLED: UnknownDeviceClassFinder | None = None


class _DonorLoader(Loader):
    """Build a capabilities module on the fly."""

    def __init__(self, device_class: str, provider: Provider) -> None:
        self._device_class = device_class
        self._provider = provider

    def create_module(self, spec: ModuleSpec) -> None:
        return None

    def exec_module(self, module: Any) -> None:
        device_class = self._device_class
        provider = self._provider

        def get_device_info() -> Any:
            """Capabilities borrowed from a supported model."""
            return provider(device_class)

        module.__doc__ = (
            f"Capabilities for {device_class}, provided by Deebot Model Support."
        )
        module.get_device_info = get_device_info
        module.__all__ = ["get_device_info"]


class UnknownDeviceClassFinder(MetaPathFinder):
    """Answer imports of unknown ``deebot_client.hardware.<class>`` modules."""

    def __init__(self, package: str, provider: Provider) -> None:
        self._package = package
        self._prefix = f"{package}."
        self.provider = provider

    def find_spec(
        self,
        fullname: str,
        path: Any = None,
        target: Any = None,
    ) -> ModuleSpec | None:
        if not fullname.startswith(self._prefix):
            return None
        device_class = fullname[len(self._prefix) :]
        if not device_class or "." in device_class:
            return None

        # A real module always wins; PathFinder is called directly so we never
        # recurse back into sys.meta_path.
        try:
            if PathFinder.find_spec(fullname, path) is not None:
                return None
        except (ImportError, ValueError):
            return None

        if device_class not in _SEEN:
            _SEEN.add(device_class)
            _LOGGER.warning(
                "Unknown device class %s detected - borrowing capabilities from "
                "the configured donor profile. Pin it in deebot_classes.json or "
                "add an entry once you know the model.",
                device_class,
            )

        return spec_from_loader(fullname, _DonorLoader(device_class, self.provider))


def install(package: str, provider: Provider) -> bool:
    """Install the finder once per process; returns True when newly installed."""
    global _INSTALLED
    if _INSTALLED is not None:
        _INSTALLED.provider = provider
        return False

    finder = UnknownDeviceClassFinder(package, provider)
    sys.meta_path.append(finder)
    _INSTALLED = finder
    _LOGGER.info("Catch-all enabled for unknown %s.* device classes", package)
    return True


def uninstall() -> bool:
    """Remove the finder (used when the last entry disables the catch-all)."""
    global _INSTALLED
    if _INSTALLED is None:
        return False
    if _INSTALLED in sys.meta_path:
        sys.meta_path.remove(_INSTALLED)
    _INSTALLED = None
    _SEEN.clear()
    return True


def is_installed() -> bool:
    """Whether the finder is currently active."""
    return _INSTALLED is not None


def intercepted() -> tuple[str, ...]:
    """Device classes that were answered by the finder in this process."""
    return tuple(sorted(_SEEN))
