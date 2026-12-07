"""Serve device classes ``deebot-client`` does not ship yet.

The library resolves a robot's capability table from
``deebot_client.hardware.<class>`` and files everything else under
``Devices.not_supported``::

    # deebot_client/api_client.py (18.x)
    if static_device_info := await get_static_device_info(device["class"]):
        mqtt.append(DeviceInfo(device, static_device_info))
    else:
        not_supported.append(device)

Because this integration owns the controller, it can answer that question
itself instead of patching the library: whatever the library rejects is offered
to :func:`adopt`, which borrows the capability table of a similar model and
hands back a regular ``DeviceInfo``. Nothing private is written, nothing is
monkeypatched, and an upgrade of ``deebot-client`` cannot silently un-patch us -
the worst it can do is make a donor module disappear, which is a clear error.

Borrowing is a real trade-off, not a no-op: the robot then exposes the
capabilities of the donor, so a function the donor lacks stays missing and a
function the donor has but the robot does not may fail at runtime. That is why
every adoption is reported in the UI instead of only in the log.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import importlib
from importlib.machinery import PathFinder
import logging
from typing import Any

from deebot_client.models import ApiDeviceInfo, DeviceInfo, StaticDeviceInfo

from .class_map import ClassMap
from .const import PROFILE_AUTO
from .profiles import PROFILE_ORDER, PROFILES, Profile

_LOGGER = logging.getLogger(__name__)

HARDWARE_PACKAGE = "deebot_client.hardware"

#: Ecovacs sells its mowers as "GOAT". Borrowing a vacuum profile for one would
#: hand the user a robot that reports impossible states, which is worse than
#: telling them it is not supported yet.
MOWER_HINTS = ("goat",)

#: Ecovacs' MQTT devices report ``company == "eco-ng"``; ``eco-legacy`` robots
#: speak XMPP and are handled by the ``sucks`` code path.
MQTT_COMPANY = "eco-ng"


class ProfileUnavailable(RuntimeError):
    """No usable donor for the requested profile."""


@dataclass(frozen=True, slots=True)
class ModelSupport:
    """How unknown device classes should be handled for one config entry."""

    default_profile: str = PROFILE_AUTO
    adopt_unknown: bool = True
    class_map: ClassMap = field(default_factory=ClassMap)

    def profile_for(self, device_class: str) -> str:
        """Return the profile to borrow for a class."""
        return self.class_map.profile_for(device_class, self.default_profile)


def _hardware_path() -> list[str] | None:
    """Return ``deebot_client.hardware.__path__`` if the library is installed."""
    try:
        module = importlib.import_module(HARDWARE_PACKAGE)
    except ModuleNotFoundError:
        return None
    return getattr(module, "__path__", None)


def profile_available(profile: Profile) -> bool:
    """Whether the donor module ships with the installed ``deebot-client``.

    ``PathFinder`` is used directly instead of ``importlib.util.find_spec`` so a
    regular ``sys.meta_path`` hook cannot make a missing module look present.
    """
    package_path = _hardware_path()
    if package_path is None:
        return False
    try:
        return (
            PathFinder.find_spec(f"{HARDWARE_PACKAGE}.{profile.module}", package_path)
            is not None
        )
    except (ImportError, ValueError, AttributeError):
        return False


def available_profiles() -> list[Profile]:
    """Installed donor profiles, most preferred first."""
    return [PROFILES[key] for key in PROFILE_ORDER if profile_available(PROFILES[key])]


def resolve_profile(preferred: str | None) -> Profile:
    """Return the donor to borrow, honouring an explicit choice."""
    if preferred and preferred != PROFILE_AUTO:
        profile = PROFILES.get(preferred)
        if profile is None:
            raise ProfileUnavailable(f"unknown profile {preferred!r}")
        if not profile_available(profile):
            raise ProfileUnavailable(
                f"profile {preferred} needs deebot-client hardware module "
                f"{profile.module}, which this installation does not ship"
            )
        return profile

    for key in PROFILE_ORDER:
        if profile_available(PROFILES[key]):
            return PROFILES[key]

    raise ProfileUnavailable(
        "none of the known donor modules is installed; update Home Assistant"
    )


_INFO_CACHE: dict[str, StaticDeviceInfo] = {}


def static_device_info(profile_key: str) -> StaticDeviceInfo:
    """Return the capability table of a donor profile (blocking)."""
    profile = resolve_profile(profile_key)
    if (cached := _INFO_CACHE.get(profile.module)) is not None:
        return cached

    module = importlib.import_module(f"{HARDWARE_PACKAGE}.{profile.module}")
    factory = getattr(module, "get_device_info", None)
    if factory is None:
        raise ProfileUnavailable(
            f"{HARDWARE_PACKAGE}.{profile.module} has no get_device_info()"
        )

    info: StaticDeviceInfo = factory()
    _INFO_CACHE[profile.module] = info
    return info


def looks_like_mower(device: ApiDeviceInfo) -> bool:
    """Whether the device name points at a lawn mower rather than a vacuum."""
    name = f"{device.get('deviceName', '')} {device.get('nick', '')}".lower()
    return any(hint in name for hint in MOWER_HINTS)


def adopt(
    devices: list[ApiDeviceInfo], support: ModelSupport
) -> tuple[list[DeviceInfo], list[tuple[ApiDeviceInfo, str]]]:
    """Turn unsupported devices into usable ones, best effort (blocking).

    Returns the adopted devices plus ``(device, reason)`` pairs for everything
    left alone, so the caller can report it instead of dropping it silently.
    """
    if not support.adopt_unknown:
        return [], [(device, "automatic adoption is disabled") for device in devices]

    adopted: list[DeviceInfo] = []
    skipped: list[tuple[ApiDeviceInfo, str]] = []

    for device in devices:
        device_class = str(device.get("class") or "")
        if not device_class:
            skipped.append((device, "the API reported no device class"))
            continue
        if device.get("company") != MQTT_COMPANY:
            skipped.append(
                (device, f"company {device.get('company')!r} is not MQTT-capable")
            )
            continue
        if looks_like_mower(device):
            skipped.append((device, "the name suggests a lawn mower, not a vacuum"))
            continue

        profile_key = support.profile_for(device_class)
        try:
            info = static_device_info(profile_key)
        except ProfileUnavailable as err:
            skipped.append((device, str(err)))
            continue
        except Exception as err:  # noqa: BLE001 - a broken donor must not abort setup
            _LOGGER.exception("Borrowing capabilities for %s failed", device_class)
            skipped.append((device, f"{type(err).__name__}: {err}"))
            continue

        adopted.append(DeviceInfo(api=device, static=info))
        _LOGGER.info(
            "Device %s (%s) uses borrowed capabilities from %s",
            device.get("deviceName") or device_class,
            device_class,
            profile_key,
        )

    return adopted, skipped


def probe(device_class: str, support: ModelSupport) -> dict[str, Any]:
    """Report what would happen for one class, without touching any state."""
    profile_key = support.profile_for(device_class)
    report: dict[str, Any] = {
        "device_class": device_class,
        "profile": profile_key,
        "adopt_unknown": support.adopt_unknown,
        "available": False,
        "device_type": None,
        "error": None,
    }
    try:
        info = static_device_info(profile_key)
    except Exception as err:  # noqa: BLE001 - this is a diagnostic
        report["error"] = f"{type(err).__name__}: {err}"
        return report

    report["available"] = True
    report["device_type"] = str(getattr(info.capabilities, "device_type", ""))
    return report
