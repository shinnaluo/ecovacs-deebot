"""Consistency checks that do not need Home Assistant installed.

These guard the things reviewers and users see immediately but no unit test
usually covers: a version bumped in one file only, a repair pointing at a
translation key that does not exist, a placeholder the string forgot, or a
config-flow step whose text was never written.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import sys

from conftest import PACKAGE

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "ecovacs_deebot"
MANIFEST = json.loads((COMPONENT / "manifest.json").read_text(encoding="utf-8"))
STRINGS = json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8"))
TRANSLATIONS = {
    path.stem: json.loads(path.read_text(encoding="utf-8"))
    for path in (COMPONENT / "translations").glob("*.json")
}


def _flatten(data, prefix: str = "") -> set[str]:
    """Every leaf path, so key drift shows up as a readable diff."""
    keys = set()
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            keys |= _flatten(value, path)
        else:
            keys.add(path)
    return keys


def _string_for(key: str) -> str:
    """All user-visible text of one issue: card text plus any fix flow steps.

    A fixable issue must not carry a top level ``description`` (Hassfest puts it
    in the same exclusion group as ``fix_flow``), so the text lives in the flow.
    """
    issue = STRINGS["issues"][key]
    text = issue["title"]
    if "description" in issue:
        text += "\n" + issue["description"]
    for step in issue.get("fix_flow", {}).get("step", {}).values():
        text += "\n" + step.get("title", "") + "\n" + step.get("description", "")
    return text


def test_every_translation_mirrors_strings():
    """HA ships translations separately from strings.json; drift breaks the UI."""
    expected = _flatten(STRINGS)
    for language, data in TRANSLATIONS.items():
        missing = expected - _flatten(data)
        extra = _flatten(data) - expected
        assert not missing, f"{language} is missing {sorted(missing)}"
        assert not extra, f"{language} has keys strings.json does not: {sorted(extra)}"


def test_versions_agree():
    """A release that bumps only one of them confuses HACS."""
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    declared = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.MULTILINE)
    assert declared, "pyproject.toml has no version"
    assert declared.group(1) == MANIFEST["version"]


def test_names_and_domain_agree():
    hacs = json.loads((ROOT / "hacs.json").read_text(encoding="utf-8"))
    assert hacs["name"] == MANIFEST["name"]
    # The folder name is the domain: HACS and HA both resolve the component by it.
    assert MANIFEST["domain"] == COMPONENT.name


def test_documentation_urls_point_at_this_repository():
    """Renaming the repository must not leave the old owner/path behind."""
    for key in ("documentation", "issue_tracker"):
        url = MANIFEST[key]
        assert url.startswith("https://github.com/"), url
        assert "ecovacs-deebot" in url, f"{key} still points at the old repo: {url}"


def _issue_calls() -> list[tuple[str, set[str]]]:
    """``(translation_key, placeholders)`` for every repair created in code."""
    found = []
    for path in COMPONENT.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name != "async_create_issue":
                continue
            kwargs = {kw.arg: kw.value for kw in node.keywords}
            key_node = kwargs.get("translation_key")
            assert isinstance(key_node, ast.Constant), (
                f"{path.name}: translation_key must be a literal so it can be checked"
            )
            placeholders = set()
            holder = kwargs.get("translation_placeholders")
            if isinstance(holder, ast.Dict):
                for key in holder.keys:
                    assert isinstance(key, ast.Constant)
                    placeholders.add(key.value)
            found.append((key_node.value, placeholders))
    return found


def test_repairs_reference_existing_strings_and_placeholders():
    calls = _issue_calls()
    assert calls, "no repairs found - did the call sites move?"

    for key, placeholders in calls:
        assert key in STRINGS.get("issues", {}), f"missing issues.{key}"
        text = _string_for(key)
        for placeholder in placeholders:
            assert f"{{{placeholder}}}" in text, (
                f"issues.{key} never uses {{{placeholder}}}"
            )
        # Any {placeholder} in the text must be supplied, or HA raises at runtime.
        used = set(re.findall(r"\{(\w+)\}", text))
        assert used <= placeholders, f"issues.{key} needs {sorted(used - placeholders)}"


def test_config_flow_steps_have_text():
    """A renamed step id silently shows an empty dialog."""
    source = (COMPONENT / "config_flow.py").read_text(encoding="utf-8")
    steps = set(re.findall(r'step_id="(\w+)"', source))
    assert steps

    declared = set(STRINGS["config"]["step"]) | set(STRINGS["options"]["step"])
    missing = steps - declared
    assert not missing, f"no strings for step(s) {sorted(missing)}"


def test_abort_and_error_reasons_have_text():
    source = (COMPONENT / "config_flow.py").read_text(encoding="utf-8")
    reasons = set(re.findall(r'reason="(\w+)"', source))
    aborts = set(re.findall(r'async_abort\(reason="(\w+)"\)', source))
    known = (
        set(STRINGS["config"]["abort"])
        | set(STRINGS["config"]["error"])
        | set(STRINGS.get("options", {}).get("error", {}))
    )
    assert (reasons | aborts) <= known, sorted((reasons | aborts) - known)


def test_profile_selector_lists_every_profile_the_code_ships(component):
    """A profile the dropdown cannot reach is a profile users cannot pick."""
    profiles = sys.modules[f"{PACKAGE}.profiles"]
    const = sys.modules[f"{PACKAGE}.const"]

    options = set(STRINGS["selector"]["profile"]["options"])
    shipped = set(profiles.PROFILE_ORDER)
    assert shipped <= options, f"selector misses {sorted(shipped - options)}"
    assert const.PROFILE_AUTO in options
    assert options - shipped == {const.PROFILE_AUTO}


def _leaf_values(data, prefix: str = "") -> dict[str, str]:
    """Same walk as ``_flatten`` but keeping the text, for translation checks."""
    values = {}
    for key, value in data.items():
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            values |= _leaf_values(value, path)
        elif isinstance(value, str):
            values[path] = value
    return values


CJK = re.compile(r"[\u4e00-\u9fff]")


def test_no_unresolved_translation_references():
    """A custom component never expands ``[%key:...]``; it would render verbatim."""
    sources = [COMPONENT / "strings.json", *(COMPONENT / "translations").glob("*.json")]
    for source in sources:
        text = source.read_text(encoding="utf-8")
        assert "[%key:" not in text, (
            f"{source.name} still contains a Lokalise reference"
        )


def test_chinese_entity_names_are_translated():
    """Entity ids are user visible; an English name means the translation was missed."""
    zh = TRANSLATIONS["zh-Hans"]
    untranslated = []
    for platform, entities in zh["entity"].items():
        for key, value in entities.items():
            name = value.get("name") if isinstance(value, dict) else value
            if not name:
                continue
            if not CJK.search(name):
                untranslated.append(f"entity.{platform}.{key} = {name}")
    assert not untranslated, "still English: " + ", ".join(untranslated)


def test_chinese_dialogs_are_translated():
    """Config/options/exceptions/services copy is what people read while setting up."""
    zh = TRANSLATIONS["zh-Hans"]
    untranslated = []
    for block in ("config", "options", "exceptions", "services"):
        for path, value in _leaf_values(zh[block]).items():
            if not CJK.search(value):
                untranslated.append(f"{block}.{path} = {value}")
    assert not untranslated, "still English: " + ", ".join(untranslated)


def _fixable_issue_keys() -> set[str]:
    """Translation keys of repairs created with ``is_fixable=True``."""
    keys = set()
    for path in COMPONENT.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name != "async_create_issue":
                continue
            kwargs = {kw.arg: kw.value for kw in node.keywords}
            fixable = kwargs.get("is_fixable")
            if not (isinstance(fixable, ast.Constant) and fixable.value is True):
                continue
            key = kwargs.get("translation_key")
            if isinstance(key, ast.Constant):
                keys.add(key.value)
    return keys


def test_fixable_repairs_ship_a_fix_flow():
    """A fixable card without a flow is a button that fails when pressed."""
    keys = _fixable_issue_keys()
    assert "model_refused" in keys, "the refused-model repair should be fixable"

    for language, data in {"strings.json": STRINGS, **TRANSLATIONS}.items():
        for key in keys:
            issue = data["issues"][key]
            assert "fix_flow" in issue, f"{language}: issues.{key} has no fix_flow"
            step = issue["fix_flow"]["step"]["init"]
            assert step.get("title"), f"{language}: issues.{key} fix step has no title"
            assert "profile" in step["data"], f"{language}: the field lost its label"

    # The hook Home Assistant looks up by name must be importable from __init__.
    init = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
    assert "from .repairs import async_create_fix_flow as async_create_fix_flow" in init


def test_abort_and_error_values_are_plain_strings():
    """Hassfest rejects a ``title``/``description`` mapping under ``config.abort``.

    Only ``issues`` takes objects; the abort and error blocks take a single
    string, and getting it wrong fails CI instead of showing a broken dialog.
    """
    for language, data in {"strings.json": STRINGS, **TRANSLATIONS}.items():
        for block in ("abort", "error"):
            for key, value in data["config"].get(block, {}).items():
                assert isinstance(value, str), f"{language}: config.{block}.{key}"


def test_reconfigure_edits_the_entry_in_place():
    """Changing the country must not mean deleting the entry and its history."""
    flow = (COMPONENT / "config_flow.py").read_text(encoding="utf-8")
    assert "async def async_step_reconfigure(" in flow
    assert "SOURCE_RECONFIGURE" in flow
    assert "self._get_reconfigure_entry()" in flow
    # Saving goes through the same update-and-reload path as reauth.
    assert "data_updates=self._input" in flow

    for language, data in {"strings.json": STRINGS, **TRANSLATIONS}.items():
        step = data["config"]["step"].get("reconfigure")
        assert step, f"{language}: config.step.reconfigure is missing"
        assert step.get("title"), f"{language}: the reconfigure dialog has no title"
        assert step.get("description"), f"{language}: nothing explains the fields"
        assert set(step["data"]) == {"username", "password", "country"}


def test_dialog_patch_ships_with_the_component():
    """The Chinese header fix lives in this repository, not upstream.

    The asset must be present, must only touch the vacuum dialog, and must be
    servable: a registered static path plus an extra frontend module, which
    only works when ``frontend``/``http`` are declared as dependencies.
    """
    const = (COMPONENT / "const.py").read_text(encoding="utf-8")
    assert 'UI_JS_FILE = "ecovacs_deebot_ui.js"' in const
    assert 'UI_JS_URL = f"/{DOMAIN}/{UI_JS_FILE}"' in const

    asset = COMPONENT / "frontend" / "ecovacs_deebot_ui.js"
    assert asset.is_file(), "the vacuum dialog patch asset is missing"
    js = asset.read_text(encoding="utf-8")
    assert 'const HOST_TAG = "ha-more-info-state-header"' in js
    assert 'const DIALOG_TAG = "more-info-vacuum"' in js, (
        "the patch must stay scoped to the vacuum dialog"
    )
    assert "adoptedStyleSheets" in js
    assert "line-height" in js
    # One parsed sheet shared by every dialog, and one injection per shadow root:
    # a new sheet per dialog would re-parse the same CSS on every open.
    assert "let sharedSheet" in js, "the stylesheet must be shared, not per dialog"
    assert "__ecovacsDeebotLayoutFix" in js, "a shadow root must be patched once"

    init = (COMPONENT / "__init__.py").read_text(encoding="utf-8")
    assert "add_extra_js_url" in init
    assert "async_register_static_paths" in init
    assert "UI_JS_URL" in init

    # Soft registration on purpose: a headless install (and the test harness)
    # ships no frontend package, so a hard dependency would fail the whole
    # integration instead of skipping the cosmetic patch. ``after_dependencies``
    # is what Hassfest asks for: ordering only, never a forced setup.
    deps = set(MANIFEST.get("dependencies", []))
    assert "frontend" not in deps, (
        "frontend must stay optional: headless installs have no hass_frontend"
    )
    after = set(MANIFEST.get("after_dependencies", []))
    assert {"frontend", "http"} <= after, f"after_dependencies: {sorted(after)}"
    assert "EVENT_HOMEASSISTANT_STARTED" in init, "no retry when setup outruns it"


def test_vacuum_rooms_attribute_is_cached_between_writes():
    """Rebuilding the room map per state write is the one real repeated cost."""
    vacuum = (COMPONENT / "vacuum.py").read_text(encoding="utf-8")
    assert "RoomsAttributesCache(slugify)" in vacuum, "the cache is not wired in"
    assert "self._rooms.rooms_for(self._room_event" in vacuum, (
        "extra_state_attributes must go through the cache"
    )
    # Adapting a verbatim upstream file is only allowed when it is declared as
    # such, otherwise ``sync_core.py --check`` fails the CI.
    sync = (ROOT / "scripts" / "sync_core.py").read_text(encoding="utf-8")
    assert '"vacuum.py"' in sync, "vacuum.py must be listed in ADAPTED"


def test_send_command_requires_params_for_area_commands():
    """The check used to be unreachable: params were normalised to {} first."""
    vacuum = (COMPONENT / "vacuum.py").read_text(encoding="utf-8")
    assert "if params is None:" in vacuum
    assert '"vacuum_send_command_params_required"' in vacuum
    # Normalising before the check would make the error impossible again.
    assert "if params is None:\n            params = {}" not in vacuum


def test_manifest_declares_our_own_logger():
    """Hassfest checks the loggers list; our warnings must count as ours."""
    assert "ecovacs_deebot" in MANIFEST["loggers"]


def test_self_hosted_mode_is_gone():
    """2.1.0 dropped self-hosted instances: cloud only, no leftover surface."""
    const = (COMPONENT / "const.py").read_text(encoding="utf-8")
    flow = (COMPONENT / "config_flow.py").read_text(encoding="utf-8")
    controller = (COMPONENT / "controller.py").read_text(encoding="utf-8")

    for source, name in (
        (const, "const.py"),
        (flow, "config_flow.py"),
        (controller, "controller.py"),
    ):
        assert "InstanceMode" not in source, f"{name} still mentions InstanceMode"
        assert "CONF_OVERRIDE_REST_URL" not in source, (
            f"{name} still reads the REST override"
        )
        assert "CONF_OVERRIDE_MQTT_URL" not in source, (
            f"{name} still reads the MQTT override"
        )
        assert "override_rest_url" not in source, (
            f"{name} still passes the REST override"
        )

    for language, data in {"strings.json": STRINGS, **TRANSLATIONS}.items():
        assert "installation_mode" not in data.get("selector", {}), language
        assert "self_hosted" not in json.dumps(data), language
        assert "override_mqtt_url" not in json.dumps(data), language
