"""Reading unsupported classes back out of ``homeassistant.log``."""

from __future__ import annotations

import importlib

from conftest import PACKAGE

#: Verbatim shape of the warning the official Ecovacs controller writes
#: (homeassistant/components/ecovacs/controller.py).
LINE = (
    "2026-12-07 10:11:12.345 WARNING (MainThread) "
    "[homeassistant.components.ecovacs.controller] "
    'Device "X11 Pro Omni" not supported. More information at '
    "https://github.com/DeebotUniverse/client.py/issues/612: "
    "{'did': 'did-1', 'name': 'X11 Pro Omni', 'class': 'a6hvwf', 'resource': 'X1'}"
)


def _discovery():
    return importlib.import_module(f"{PACKAGE}.discovery")


def test_parses_name_and_class(component):
    found = _discovery().parse_log(LINE)

    assert found == [{"device_class": "a6hvwf", "name": "X11 Pro Omni", "count": 1}]


def test_dedupes_and_counts(component):
    found = _discovery().parse_log("\n".join([LINE, LINE, LINE]))

    assert len(found) == 1
    assert found[0]["count"] == 3


def test_most_frequent_first(component):
    other = LINE.replace("X11 Pro Omni", "T90 Pro Omni").replace("a6hvwf", "twunby")

    found = _discovery().parse_log("\n".join([LINE, other, other]))

    assert [item["device_class"] for item in found] == ["twunby", "a6hvwf"]


def test_ignores_unrelated_lines(component):
    text = "\n".join(
        [
            "2026-12-07 INFO [homeassistant.core] Starting Home Assistant",
            "Device 'odd quotes' not supported",
            "class: not-a-class",
            LINE,
        ]
    )

    assert [item["device_class"] for item in _discovery().parse_log(text)] == ["a6hvwf"]


def test_scan_missing_log_is_empty(tmp_path, component):
    assert _discovery().scan_log(tmp_path / "absent.log") == []


def test_scan_reads_only_the_tail(tmp_path, component):
    path = tmp_path / "homeassistant.log"
    path.write_text("noise\n" * 5000 + LINE + "\n", encoding="utf-8")

    found = _discovery().scan_log(path, limit=200)

    # The warning sits in the tail, so it is still found.
    assert found and found[0]["device_class"] == "a6hvwf"

    path.write_text("noise\n" * 5000 + "\n" + LINE + "\n" + "x" * 400, encoding="utf-8")
    # Now the line is outside a 200 byte window from the end.
    assert _discovery().scan_log(path, limit=200) == []


def test_scan_reads_the_rotated_file_too(tmp_path, component):
    """After a restart the warning sits in the previous file, not the current one."""
    (tmp_path / "homeassistant.log.1").write_text(LINE + "\n", encoding="utf-8")
    (tmp_path / "homeassistant.log").write_text(
        "2026-12-07 INFO [homeassistant.core] Starting Home Assistant\n",
        encoding="utf-8",
    )

    found, used = _discovery().scan_logs(
        [tmp_path / "homeassistant.log", tmp_path / "homeassistant.log.1"]
    )

    assert [item["device_class"] for item in found] == ["a6hvwf"]
    assert used == ["homeassistant.log", "homeassistant.log.1"]


def test_scan_merges_counts_across_files(tmp_path, component):
    (tmp_path / "homeassistant.log.1").write_text(LINE + "\n", encoding="utf-8")
    (tmp_path / "homeassistant.log").write_text(LINE + "\n" + LINE, encoding="utf-8")

    found, _used = _discovery().scan_logs(
        [tmp_path / "homeassistant.log", tmp_path / "homeassistant.log.1"]
    )

    assert found[0]["count"] == 3
    assert found[0]["name"] == "X11 Pro Omni"


def test_scan_skips_paths_it_cannot_read(tmp_path, component):
    empty = tmp_path / "homeassistant.log.2"
    empty.write_text("", encoding="utf-8")

    found, used = _discovery().scan_logs(
        [tmp_path / "absent.log", empty, tmp_path / "dir-that-does-not-exist"]
    )

    assert found == []
    assert used == []


def test_readable_logs_keeps_the_given_order(tmp_path, component):
    first = tmp_path / "a.log"
    second = tmp_path / "b.log"
    first.write_text(LINE, encoding="utf-8")
    second.write_text(LINE, encoding="utf-8")

    assert _discovery().readable_logs([second, first]) == [second, first]
