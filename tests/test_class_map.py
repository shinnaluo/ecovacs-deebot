"""Parsing of the declarative ``deebot_classes.json`` mapping."""

from __future__ import annotations

import importlib

from conftest import PACKAGE


def _class_map():
    return importlib.import_module(f"{PACKAGE}.class_map")


def test_parses_classes(component):
    parsed = _class_map().parse_class_map({"a6hvwf": "x9_pro_omni", "AB12CD": "auto"})

    assert parsed.errors == ()
    assert parsed.classes == {"a6hvwf": "x9_pro_omni", "ab12cd": "auto"}
    assert parsed.profile_for("a6hvwf") == "x9_pro_omni"
    assert parsed.profile_for("unknown") == "auto"


def test_default_is_not_a_class(component):
    parsed = _class_map().parse_class_map({"default": "x2_omni", "a6hvwf": "auto"})

    assert parsed.default == "x2_omni"
    assert "default" not in parsed.classes
    assert parsed.profile_for("whatever") == "x2_omni"


def test_unknown_profile_is_reported_not_raised(component):
    parsed = _class_map().parse_class_map({"a6hvwf": "no_such_profile"})

    assert parsed.classes == {}
    assert len(parsed.errors) == 1
    assert "no_such_profile" in parsed.errors[0]


def test_comment_keys_and_non_string_values(component):
    parsed = _class_map().parse_class_map(
        {"_comment": "ignored", "_todo": "x", "a6hvwf": 3}
    )

    assert parsed.classes == {}
    assert len(parsed.errors) == 1
    assert "int" in parsed.errors[0]


def test_bad_root_value(component):
    assert _class_map().parse_class_map(["a6hvwf"]).errors


def test_load_missing_file_is_empty(tmp_path, component):
    parsed = _class_map().load_class_map(str(tmp_path / "nope.json"))

    assert parsed.classes == {}
    assert parsed.default is None
    assert parsed.errors == ()


def test_load_broken_json_reports_error(tmp_path, component):
    path = tmp_path / "deebot_classes.json"
    path.write_text("{not json", encoding="utf-8")

    parsed = _class_map().load_class_map(str(path))

    assert parsed.errors
    assert "cannot read file" in parsed.errors[0]
