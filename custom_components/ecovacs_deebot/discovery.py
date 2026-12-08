"""Find the device class of models the library does not know yet.

The official Ecovacs integration logs one warning per unsupported robot::

    Device "X11 Pro Omni" not supported. More information at
    https://github.com/DeebotUniverse/client.py/issues/612:
    {'did': '...', 'name': 'X11 Pro Omni', 'class': 'a6hvwf', ...}

Reading that back is the only place the class appears without a login, so
``scan_unknown_classes`` turns the log into a ready-to-use candidate list.
"""

from __future__ import annotations

from collections.abc import Iterable
import logging
from pathlib import Path
import re
from typing import TypedDict

_LOGGER = logging.getLogger(__name__)

#: Only the tail of the log is read - a full homeassistant.log can be huge.
TAIL_BYTES = 2 * 1024 * 1024

_NOT_SUPPORTED = re.compile(r'Device "(?P<name>[^"]+)" not supported')
_DEVICE_CLASS = re.compile(r"'class':\s*'(?P<device_class>[a-z0-9]{4,32})'")


class Candidate(TypedDict):
    """One device class found in a log, and how often it was named."""

    device_class: str
    name: str
    count: int


def _tail(path: Path, limit: int) -> str:
    """Return the last ``limit`` bytes of ``path`` as text."""
    size = path.stat().st_size
    with path.open("rb") as file_handle:
        if size > limit:
            file_handle.seek(size - limit)
        return file_handle.read().decode("utf-8", errors="replace")


def parse_log(text: str) -> list[Candidate]:
    """Extract unsupported classes from log text, most frequent first."""
    found: dict[str, Candidate] = {}

    for line in text.splitlines():
        if "not supported" not in line:
            continue
        match = _DEVICE_CLASS.search(line)
        if match is None:
            continue
        device_class = match.group("device_class")
        entry = found.setdefault(
            device_class, {"device_class": device_class, "name": "", "count": 0}
        )
        entry["count"] += 1
        name = _NOT_SUPPORTED.search(line)
        if name is not None:
            entry["name"] = name.group("name")

    return sorted(
        found.values(), key=lambda item: (-item["count"], item["device_class"])
    )


def scan_log(path: Path | str, limit: int = TAIL_BYTES) -> list[Candidate]:
    """Scan ``homeassistant.log``; returns an empty list when it is unreadable."""
    log_path = Path(path)
    try:
        text = _tail(log_path, limit)
    except OSError as err:
        _LOGGER.debug("Cannot read %s: %s", log_path, err)
        return []
    return parse_log(text)


def readable_logs(paths: Iterable[Path | str]) -> list[Path]:
    """Return every candidate that exists and is readable, in the given order."""
    usable: list[Path] = []
    for candidate in paths:
        path = Path(candidate)
        try:
            if path.is_file() and path.stat().st_size:
                usable.append(path)
        except OSError as err:
            _LOGGER.debug("Skipping %s: %s", path, err)
    return usable


def scan_logs(
    paths: Iterable[Path | str], limit: int = TAIL_BYTES
) -> tuple[list[Candidate], list[str]]:
    """Scan several log files and merge what they say about unknown classes.

    Home Assistant may be told to write somewhere else than
    ``homeassistant.log``, and the file is rotated on restart - the warning
    that names the class can sit in any of them. Reading one hard-coded path
    misses the case it was written for.

    Returns the merged findings, most frequent first, and the files actually
    read, so the caller can report where the answer came from.
    """
    merged: dict[str, Candidate] = {}
    used: list[str] = []

    for path in readable_logs(paths):
        used.append(path.name)
        for item in scan_log(path, limit):
            device_class = item["device_class"]
            target = merged.setdefault(
                device_class, {"device_class": device_class, "name": "", "count": 0}
            )
            target["count"] += item["count"]
            if not target["name"] and item["name"]:
                target["name"] = item["name"]

    found = sorted(
        merged.values(),
        key=lambda item: (-item["count"], item["device_class"]),
    )
    return found, used
