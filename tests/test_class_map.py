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


def test_set_class_creates_file(tmp_path, component):
    path = tmp_path / "deebot_classes.json"

    parsed = _class_map().set_class(str(path), "a6hvwf", "x9_pro_omni")

    assert parsed.classes == {"a6hvwf": "x9_pro_omni"}
    assert path.read_text(encoding="utf-8").startswith('{\n  "a6hvwf"')


def test_set_class_keeps_user_keys(tmp_path, component):
    path = tmp_path / "deebot_classes.json"
    path.write_text(
        '{"_comment": "mine", "default": "auto", "ab12cd": "auto"}', encoding="utf-8"
    )

    parsed = _class_map().set_class(str(path), "a6hvwf", "x9_pro_omni")

    raw = path.read_text(encoding="utf-8")
    assert "_comment" in raw
    assert parsed.default == "auto"
    assert parsed.classes == {"ab12cd": "auto", "a6hvwf": "x9_pro_omni"}


def test_set_class_updates_existing_key(tmp_path, component):
    path = tmp_path / "deebot_classes.json"
    path.write_text('{"a6hvwf": "x2_omni"}', encoding="utf-8")

    parsed = _class_map().set_class(str(path), "a6hvwf", "x9_pro_omni")

    assert parsed.classes == {"a6hvwf": "x9_pro_omni"}


def test_set_class_refuses_broken_file(tmp_path, component):
    path = tmp_path / "deebot_classes.json"
    path.write_text("{broken", encoding="utf-8")

    try:
        _class_map().set_class(str(path), "a6hvwf", "x9_pro_omni")
    except ValueError:
        pass
    else:  # pragma: no cover - the point is the raise
        raise AssertionError("broken JSON must not be overwritten")

    assert path.read_text(encoding="utf-8") == "{broken"


def test_set_class_refuses_unknown_profile(tmp_path, component):
    """A typo must stop before the file, not inside it."""
    path = tmp_path / "deebot_classes.json"
    path.write_text('{"ab12cd": "auto"}', encoding="utf-8")

    try:
        _class_map().set_class(str(path), "a6hvwf", "no_such_profile")
    except ValueError:
        pass
    else:  # pragma: no cover - the point is the raise
        raise AssertionError("an unknown profile must not reach the file")

    assert path.read_text(encoding="utf-8") == '{"ab12cd": "auto"}'


def test_class_names_are_normalised(tmp_path, component):
    """The file is hand-edited: surrounding case and spaces must not matter."""
    path = tmp_path / "deebot_classes.json"

    parsed = _class_map().set_class(str(path), "  A6HVWF ", "x9_pro_omni")
    assert parsed.classes == {"a6hvwf": "x9_pro_omni"}
    assert "A6HVWF" not in path.read_text(encoding="utf-8")

    parsed = _class_map().remove_class(str(path), "A6HVWF")
    assert parsed.classes == {}


def test_remove_class_keeps_other_entries(tmp_path, component):
    path = tmp_path / "deebot_classes.json"
    path.write_text(
        '{"_comment": "mine", "default": "auto", "a6hvwf": "auto", "ab12cd": "auto"}',
        encoding="utf-8",
    )

    parsed = _class_map().remove_class(str(path), "a6hvwf")

    raw = path.read_text(encoding="utf-8")
    assert "_comment" in raw and "ab12cd" in raw
    assert parsed.classes == {"ab12cd": "auto"}
    assert parsed.default == "auto"


def test_remove_missing_class_is_not_an_error(tmp_path, component):
    path = tmp_path / "deebot_classes.json"
    path.write_text('{"ab12cd": "auto"}', encoding="utf-8")

    parsed = _class_map().remove_class(str(path), "a6hvwf")

    assert parsed.classes == {"ab12cd": "auto"}


def test_remove_class_without_file(tmp_path, component):
    parsed = _class_map().remove_class(str(tmp_path / "absent.json"), "a6hvwf")

    assert parsed.classes == {} and parsed.errors == ()
