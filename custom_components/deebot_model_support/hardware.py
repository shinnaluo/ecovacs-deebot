"""Register an unsupported device class inside ``deebot-client``.

How the library resolves a class (deebot-client 18.x,
``deebot_client/hardware/__init__.py``)::

    _DEVICES: dict[str, StaticDeviceInfo] = {}
    _NOT_FOUND: set[str] = set()

    async def get_static_device_info(class_):
        if device := _DEVICES.get(class_):
            return device
        if class_ in _NOT_FOUND:
            return None
        module = importlib.import_module(f"{__package__}.{class_}")
        device = module.get_device_info()
        _DEVICES[class_] = device
        return device

The cache is consulted *before* the file system, so writing a process-local
entry is enough to make an unknown class work. That is deliberately chosen over
the two common alternatives:

* copying ``a6hvwf.py`` into ``site-packages`` - lost on every container
  restart / Home Assistant upgrade, needs a writable install directory, and
  silently mixes our file with the upstream package;
* forking the whole ``ecovacs`` core component - every Home Assistant release
  has to be re-synced by hand.

If a future deebot-client renames the private caches, we fall back to aliasing
the module object in ``sys.modules`` (what the community patches do), so the
integration degrades instead of breaking.
"""

from __future__ import annotations

import importlib
import logging
import sys
from dataclasses import dataclass
from importlib.machinery import PathFinder
from types import ModuleType
from typing import Any

from .const import DEFAULT_DEVICE_CLASS, PROFILE_AUTO
from .profiles import PROFILE_ORDER, PROFILES, Profile

_LOGGER = logging.getLogger(__name__)

HARDWARE_PACKAGE = "deebot_client.hardware"
CLIENT_PACKAGE = "deebot_client"


class DeebotClientMissing(RuntimeError):
    """``deebot-client`` is not installed (set up Ecovacs first)."""


class ProfileError(RuntimeError):
    """No usable donor profile for the installed deebot-client."""


@dataclass(frozen=True, slots=True)
class Registration:
    """Outcome of a successful registration.

    ``mechanism`` is one of:

    ``registry``
        written into ``_DEVICES`` (the normal path);
    ``module-alias``
        the private cache was renamed, ``sys.modules`` was aliased instead;
    ``native``
        the installed deebot-client already ships this class, nothing was done.
    """

    device_class: str
    profile: Profile | None
    mechanism: str


_REGISTERED: dict[str, Registration] = {}


def _hardware_module() -> ModuleType:
    """Import ``deebot_client.hardware`` or fail with an actionable message."""
    try:
        return importlib.import_module(HARDWARE_PACKAGE)
    except ModuleNotFoundError as err:  # pragma: no cover - depends on install
        raise DeebotClientMissing(
            "deebot-client is not installed. Add the official Ecovacs "
            "integration once, then reload this integration."
        ) from err


def client_version() -> str | None:
    """Return the installed deebot-client version, if any."""
    try:
        from importlib.metadata import version

        return version("deebot-client")
    except Exception:  # noqa: BLE001 - diagnostics must never raise
        return None


def profile_available(profile: Profile) -> bool:
    """Check whether the donor module ships with the installed library.

    Raises :class:`DeebotClientMissing` when the library itself is absent.

    ``PathFinder`` is used directly on purpose: ``importlib.util.find_spec``
    would honour ``sys.meta_path``, and the catch-all finder lives there. A
    missing donor module would then be reported as "available" and its
    ``get_device_info()`` would call back into profile resolution - a recursion
    instead of a clear error.
    """
    hardware = _hardware_module()

    package_path = getattr(hardware, "__path__", None)
    if package_path is None:
        return False

    fullname = f"{HARDWARE_PACKAGE}.{profile.module}"
    try:
        return PathFinder.find_spec(fullname, package_path) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def available_profiles() -> list[Profile]:
    """Return installed donor profiles, most preferred first."""
    try:
        return [
            PROFILES[key] for key in PROFILE_ORDER if profile_available(PROFILES[key])
        ]
    except DeebotClientMissing:
        return []


def resolve_profile(preferred: str | None) -> Profile:
    """Return the profile to use, honouring an explicit choice."""
    if preferred and preferred != PROFILE_AUTO:
        profile = PROFILES.get(preferred)
        if profile is None:
            raise ProfileError(f"Unknown profile: {preferred}")
        if not profile_available(profile):
            raise ProfileError(
                f"Profile {preferred} needs deebot-client module "
                f"{profile.module}, which this version does not ship."
            )
        return profile

    for key in PROFILE_ORDER:
        profile = PROFILES[key]
        if profile_available(profile):
            return profile

    raise ProfileError(
        "None of the known donor modules is present in the installed "
        "deebot-client. Update deebot-client / Home Assistant."
    )


def _load_donor(profile: Profile) -> tuple[Any, ModuleType]:
    """Import the donor module and build its ``StaticDeviceInfo``."""
    module = importlib.import_module(f"{HARDWARE_PACKAGE}.{profile.module}")
    factory = getattr(module, "get_device_info", None)
    if factory is None:
        raise ProfileError(
            f"Module {profile.module} has no get_device_info() - "
            "deebot-client layout changed."
        )
    return factory(), module


def device_info_for(profile: str | None = PROFILE_AUTO) -> Any:
    """Return a donor ``StaticDeviceInfo`` for a profile key.

    Used by the catch-all finder, which needs the value without registering a
    class name. Blocking, call it from an executor.
    """
    info, _module = _load_donor(resolve_profile(profile))
    return info


def clear_negative_cache() -> int:
    """Forget every 'this class is unsupported' answer; returns how many.

    The library caches negative lookups forever, so a class probed before the
    catch-all was enabled would never be retried.
    """
    hardware = _hardware_module()
    not_found = getattr(hardware, "_NOT_FOUND", None)
    if not isinstance(not_found, set) or not not_found:
        return 0
    count = len(not_found)
    not_found.clear()
    return count


def _register_in_cache(device_class: str, info: Any) -> bool:
    """Insert the device info into the library's in-memory caches."""
    hardware = _hardware_module()

    devices = getattr(hardware, "_DEVICES", None)
    if not isinstance(devices, dict):
        return False

    devices[device_class] = info

    not_found = getattr(hardware, "_NOT_FOUND", None)
    if isinstance(not_found, set):
        # The class was very likely probed before we loaded, and the negative
        # result is cached. Without this discard the robot stays invisible.
        not_found.discard(device_class)

    importlib.invalidate_caches()
    return True


def _alias_module(device_class: str, module: ModuleType) -> bool:
    """Fallback: expose the donor module under the missing class name."""
    hardware = _hardware_module()

    not_found = getattr(hardware, "_NOT_FOUND", None)
    if isinstance(not_found, set):
        not_found.discard(device_class)

    sys.modules.setdefault(f"{HARDWARE_PACKAGE}.{device_class}", module)
    importlib.invalidate_caches()
    return True


def native_module_exists(device_class: str) -> bool:
    """Whether the installed library already ships a module for this class.

    Checked before anything is written: once upstream adds e.g. ``a6hvwf``,
    this component must step aside instead of silently replacing the real
    capability definition with a borrowed one.
    """
    hardware = _hardware_module()

    package_path = getattr(hardware, "__path__", None)
    if package_path is None:
        return False

    fullname = f"{HARDWARE_PACKAGE}.{device_class}"
    try:
        return PathFinder.find_spec(fullname, package_path) is not None
    except (ImportError, ValueError, AttributeError):
        return False


def register(
    device_class: str = DEFAULT_DEVICE_CLASS,
    profile: str | None = PROFILE_AUTO,
) -> Registration:
    """Make ``device_class`` resolvable by deebot-client.

    Blocking, call it from an executor.
    """
    if native_module_exists(device_class):
        registration = Registration(
            device_class=device_class,
            profile=None,
            mechanism="native",
        )
        _REGISTERED[device_class] = registration
        _LOGGER.info(
            "Device class %s is already supported by deebot-client %s - "
            "leaving the official definition untouched",
            device_class,
            client_version(),
        )
        return registration

    chosen = resolve_profile(profile)
    info, module = _load_donor(chosen)

    mechanism = "registry"
    if not _register_in_cache(device_class, info):
        _LOGGER.warning(
            "deebot-client %s has no _DEVICES cache; falling back to module alias",
            client_version(),
        )
        _alias_module(device_class, module)
        mechanism = "module-alias"

    registration = Registration(
        device_class=device_class,
        profile=chosen,
        mechanism=mechanism,
    )
    _REGISTERED[device_class] = registration
    _LOGGER.info(
        "Device class %s now uses %s (%s, %s)",
        device_class,
        chosen.model,
        chosen.module,
        mechanism,
    )
    return registration


def is_registered(device_class: str = DEFAULT_DEVICE_CLASS) -> bool:
    """Whether we registered the class in this process."""
    return device_class in _REGISTERED


def unregister(device_class: str) -> bool:
    """Undo our registration for one class; returns whether anything changed.

    The class goes back into the negative cache instead of being deleted
    outright, so the library keeps answering "unsupported" - which is exactly
    the state a user expects after unpinning a class.
    """
    registration = _REGISTERED.pop(device_class, None)
    if registration is None:
        return False

    if registration.mechanism == "native":
        # Upstream owns this class; touching the caches would hide it.
        _LOGGER.info("Device class %s stays with deebot-client", device_class)
        return True

    hardware = _hardware_module()

    devices = getattr(hardware, "_DEVICES", None)
    if isinstance(devices, dict):
        devices.pop(device_class, None)

    not_found = getattr(hardware, "_NOT_FOUND", None)
    if isinstance(not_found, set):
        not_found.add(device_class)

    for module_name in (f"{HARDWARE_PACKAGE}.{device_class}",):
        sys.modules.pop(module_name, None)

    importlib.invalidate_caches()
    _LOGGER.info(
        "Device class %s is no longer registered by this integration", device_class
    )
    return True


def seam_status() -> dict[str, Any]:
    """What the installed library still exposes, for diagnostics.

    ``registry`` is the mechanism we prefer; ``module-alias`` is the fallback
    used when a future version renames the private caches. Seeing ``False``
    here in an issue report explains a lot in one line.
    """
    try:
        hardware = _hardware_module()
    except DeebotClientMissing:
        return {"installed": False}

    return {
        "installed": True,
        "devices_cache": isinstance(getattr(hardware, "_DEVICES", None), dict),
        "negative_cache": isinstance(getattr(hardware, "_NOT_FOUND", None), set),
        "resolver": callable(getattr(hardware, "get_static_device_info", None)),
        "package_path": str(getattr(hardware, "__path__", "")),
    }


def _probe(device_class: str) -> tuple[bool, str, str | None]:
    """Resolve one class the way deebot-client would; returns (ok, source, error)."""
    hardware = _hardware_module()

    devices = getattr(hardware, "_DEVICES", None)
    if isinstance(devices, dict) and devices.get(device_class) is not None:
        return True, "cache", None

    fullname = f"{HARDWARE_PACKAGE}.{device_class}"
    try:
        module = importlib.import_module(fullname)
    except Exception as err:  # noqa: BLE001 - the message is the point
        return False, "missing", f"{type(err).__name__}: {err}"

    factory = getattr(module, "get_device_info", None)
    if factory is None:
        return False, "module", f"{fullname} has no get_device_info()"

    try:
        factory()
    except Exception as err:  # noqa: BLE001 - donor module itself is broken
        return False, "module", f"{type(err).__name__}: {err}"

    return True, "module", None


def health(device_classes: list[str]) -> dict[str, dict[str, Any]]:
    """Resolve each class for real and report why it would (not) work.

    A registration that succeeds is not proof the class is usable: the write
    can land in a cache the current library no longer reads, or the donor
    module can import while its capability table fails to build. Both look
    identical to a user ("the robot is still missing"), so this probe exists.

    Blocking, call it from an executor.
    """
    report: dict[str, dict[str, Any]] = {}

    for device_class in device_classes:
        registration = _REGISTERED.get(device_class)
        try:
            ok, source, error = _probe(device_class)
        except DeebotClientMissing as err:
            ok, source, error = False, "missing", str(err)

        report[device_class] = {
            "registered": registration is not None,
            "mechanism": registration.mechanism if registration else None,
            "profile": (
                registration.profile.key
                if registration and registration.profile
                else None
            ),
            "resolves": ok,
            "source": source,
            "error": error,
        }

    return report


def registered() -> dict[str, Registration]:
    """Copy of the registrations made by this integration."""
    return dict(_REGISTERED)
