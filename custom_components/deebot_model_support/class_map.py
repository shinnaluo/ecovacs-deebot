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

import json
import os
from dataclasses import dataclass, field
from typing import Any

from .const import PROFILE_AUTO
from .profiles import PROFILES

DEFAULT_KEY = "default"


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
            known = ", ".join([PROFILE_AUTO, *PROFILES])
            errors.append(f"{key}: unknown profile {profile!r} (known: {known})")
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


def set_class(path: str, device_class: str, profile: str) -> ClassMap:
    """Add or update one class in ``path``, leaving other keys untouched.

    Blocking, call it from an executor. Raises ``OSError``/``ValueError`` so the
    caller can turn the failure into a visible service error instead of writing
    a half-broken file over the user's own entries.
    """
    existing: dict[str, Any] = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as file_handle:
            raw = json.load(file_handle)
        if not isinstance(raw, dict):
            raise ValueError("root value must be a JSON object")
        existing = raw

    existing[device_class] = profile

    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as file_handle:
        file_handle.write(json.dumps(existing, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp_path, path)

    return parse_class_map(existing)


def remove_class(path: str, device_class: str) -> ClassMap:
    """Drop one class from ``path``; a missing key is not an error.

    Blocking, call it from an executor. Same failure contract as
    :func:`set_class`: a file that cannot be parsed is never overwritten.
    """
    if not os.path.isfile(path):
        return ClassMap()

    with open(path, encoding="utf-8") as file_handle:
        raw = json.load(file_handle)
    if not isinstance(raw, dict):
        raise ValueError("root value must be a JSON object")

    raw.pop(device_class, None)

    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as file_handle:
        file_handle.write(json.dumps(raw, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp_path, path)

    return parse_class_map(raw)
