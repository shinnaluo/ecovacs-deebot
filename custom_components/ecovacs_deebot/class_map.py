"""Parse ``deebot_classes.json`` - a data-only device class mapping.

Same idea as openHAB's ``custom_device_descs.json`` (``deviceClass`` ->
``deviceClassLink``): a user who owns an unsupported model should be able to fix
it with one line of configuration, without touching Python or the UI.

Example ``<config>/deebot_classes.json``::

    {
      "_comment": "keys starting with _ are ignored",
      "default": "auto",
      "a6hvwf": "x9_pro_omni",
      "ab12cd": "x2_omni"
    }

``default`` is the profile used for every class that is not listed; when it is
present, unknown classes are taken over automatically.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from typing import Any

from .const import PROFILE_AUTO
from .profiles import PROFILES

DEFAULT_KEY = "default"

#: Error text listing the profiles a user may write, built once at import.
KNOWN_PROFILES = ", ".join([PROFILE_AUTO, *PROFILES])


@dataclass(frozen=True, slots=True)
class ClassMap:
    """Validated mapping read from the config file."""

    default: str | None = None
    classes: dict[str, str] = field(default_factory=dict)
    errors: tuple[str, ...] = ()

    def profile_for(self, device_class: str, fallback: str = PROFILE_AUTO) -> str:
        """Return the profile to use for a class."""
        return self.classes.get(device_class, self.default or fallback)


def _valid_profile(value: str) -> bool:
    return value == PROFILE_AUTO or value in PROFILES


def parse_class_map(raw: Any) -> ClassMap:
    """Validate the parsed JSON payload.

    Never raises: a broken file must not stop Home Assistant from booting, so
    problems come back as human readable strings in ``errors``.
    """
    if raw is None:
        return ClassMap()
    if not isinstance(raw, dict):
        return ClassMap(errors=("root value must be a JSON object",))

    default: str | None = None
    classes: dict[str, str] = {}
    errors: list[str] = []

    for key, value in raw.items():
        if not isinstance(key, str) or key.startswith("_"):
            continue
        if not isinstance(value, str):
            errors.append(
                f"{key}: profile must be a string, got {type(value).__name__}"
            )
            continue
        profile = value.strip()
        if not _valid_profile(profile):
            errors.append(
                f"{key}: unknown profile {profile!r} (known: {KNOWN_PROFILES})"
            )
            continue
        if key == DEFAULT_KEY:
            default = profile
            continue
        classes[key.strip().lower()] = profile

    return ClassMap(default=default, classes=classes, errors=tuple(errors))


def load_class_map(path: str) -> ClassMap:
    """Read ``path`` and validate it. Blocking; never raises."""
    if not os.path.isfile(path):
        return ClassMap()

    try:
        with open(path, encoding="utf-8") as file_handle:
            raw = json.load(file_handle)
    except (OSError, ValueError) as err:
        return ClassMap(errors=(f"cannot read file: {err}",))

    return parse_class_map(raw)


def _read_payload(path: str) -> dict[str, Any]:
    """Read the JSON object stored in ``path``.

    Blocking. Raises ``OSError``/``ValueError``: the callers below write the
    file back, so a payload they cannot understand must stop them instead of
    being replaced by a half-empty one.
    """
    with open(path, encoding="utf-8") as file_handle:
        raw = json.load(file_handle)
    if not isinstance(raw, dict):
        raise ValueError("root value must be a JSON object")
    return raw


def _write_payload(path: str, payload: dict[str, Any]) -> None:
    """Replace ``path`` atomically with ``payload``.

    Blocking. The JSON is written to a sibling first and then swapped in with
    ``os.replace``, so a crash halfway through cannot leave the user with a
    truncated mapping file.
    """
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as file_handle:
        file_handle.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp_path, path)


def set_class(path: str, device_class: str, profile: str) -> ClassMap:
    """Add or update one class in ``path``, leaving other keys untouched.

    Blocking, call it from an executor. Raises ``OSError``/``ValueError`` so the
    caller can turn the failure into a visible service error instead of writing
    a half-broken file over the user's own entries.
    """
    device_class = device_class.strip().lower()
    profile = profile.strip()
    if not _valid_profile(profile):
        raise ValueError(f"unknown profile {profile!r} (known: {KNOWN_PROFILES})")

    payload = _read_payload(path) if os.path.isfile(path) else {}
    payload[device_class] = profile
    _write_payload(path, payload)

    return parse_class_map(payload)


def remove_class(path: str, device_class: str) -> ClassMap:
    """Drop one class from ``path``; a missing key is not an error.

    Blocking, call it from an executor. Same failure contract as
    :func:`set_class`: a file that cannot be parsed is never overwritten.
    """
    if not os.path.isfile(path):
        return ClassMap()

    payload = _read_payload(path)
    payload.pop(device_class.strip().lower(), None)
    _write_payload(path, payload)

    return parse_class_map(payload)
