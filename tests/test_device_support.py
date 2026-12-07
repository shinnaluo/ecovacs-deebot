"""Borrowing a capability table for a robot the library does not know."""

from __future__ import annotations

import importlib

from conftest import PACKAGE
import pytest

X11 = {
    "class": "a6hvwf",
    "company": "eco-ng",
    "deviceName": "DEEBOT X11 PRO OMNI",
    "did": "did-1",
    "name": "E123456789",
    "resource": "res",
}


def _support():
    return importlib.import_module(f"{PACKAGE}.device_support")


def _class_map():
    return importlib.import_module(f"{PACKAGE}.class_map")


def _model(**kwargs):
    support = _support()
    return support.ModelSupport(**kwargs)


def test_auto_picks_the_newest_installed_donor(fake_client):
    """ilt3k8 (X9 PRO OMNI) ships in the stub and is first in preference order."""
    profile = _support().resolve_profile("auto")

    assert profile.key == "x9_pro_omni"
    assert profile.module == "ilt3k8"


def test_explicit_profile_is_respected(fake_client):
    profile = _support().resolve_profile("x5_pro_omni")

    assert profile.module == "mxse7w"


def test_profile_missing_from_the_library_is_a_clear_error(fake_client):
    support = _support()

    with pytest.raises(support.ProfileUnavailable, match="e6ofmn"):
        support.resolve_profile("x2_omni")

    with pytest.raises(support.ProfileUnavailable, match="unknown profile"):
        support.resolve_profile("nope")


def test_unknown_class_is_adopted(fake_client):
    adopted, skipped = _support().adopt([X11], _model())

    assert not skipped
    assert len(adopted) == 1
    assert adopted[0].api is X11
    assert adopted[0].static.capabilities.module == "ilt3k8"


def test_class_map_overrides_the_default_profile(fake_client):
    mapping = _class_map().parse_class_map({"a6hvwf": "x5_pro_omni"})
    adopted, _ = _support().adopt([X11], _model(class_map=mapping))

    assert adopted[0].static.capabilities.module == "mxse7w"


def test_file_default_applies_to_unlisted_classes(fake_client):
    mapping = _class_map().parse_class_map({"default": "x5_pro_omni"})
    model = _model(
        default_profile=mapping.default or "auto",
        class_map=mapping,
    )
    adopted, _ = _support().adopt([X11], model)

    assert adopted[0].static.capabilities.module == "mxse7w"


def test_adoption_can_be_switched_off(fake_client):
    adopted, skipped = _support().adopt([X11], _model(adopt_unknown=False))

    assert not adopted
    assert skipped == [(X11, "automatic adoption is disabled")]


def test_mower_is_never_adopted(fake_client):
    """A GOAT mower served vacuum capabilities would report nonsense states."""
    goat = {**X11, "class": "abcd12", "deviceName": "GOAT G1-2000"}

    adopted, skipped = _support().adopt([goat], _model())

    assert not adopted
    assert "lawn mower" in skipped[0][1]


def test_other_protocols_are_left_alone(fake_client):
    legacy = {**X11, "class": "ab12cd", "company": "eco-legacy"}

    adopted, skipped = _support().adopt([legacy], _model())

    assert not adopted
    assert "not MQTT-capable" in skipped[0][1]


def test_device_without_a_class_is_reported(fake_client):
    broken = {key: value for key, value in X11.items() if key != "class"}

    adopted, skipped = _support().adopt([broken], _model())

    assert not adopted
    assert "no device class" in skipped[0][1]


def test_unavailable_donor_skips_instead_of_raising(fake_client):
    mapping = _class_map().parse_class_map({"a6hvwf": "x2_omni"})

    adopted, skipped = _support().adopt([X11], _model(class_map=mapping))

    assert not adopted
    assert "e6ofmn" in skipped[0][1]


def test_probe_reports_a_usable_profile(fake_client):
    report = _support().probe("a6hvwf", _model())

    assert report["available"] is True
    assert report["profile"] == "auto"
    assert report["device_type"] == "vacuum"
    assert report["error"] is None


def test_probe_reports_a_broken_mapping(fake_client):
    mapping = _class_map().parse_class_map({"a6hvwf": "x2_omni"})

    report = _support().probe("a6hvwf", _model(class_map=mapping))

    assert report["available"] is False
    assert "e6ofmn" in report["error"]
