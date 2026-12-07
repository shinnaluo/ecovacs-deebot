"""Two integrations, one Ecovacs account: detect it, never touch the other one.

The rule these tests pin down: we only read the core entry. Nothing here may
delete or disable a config entry belonging to ``ecovacs``, because that is the
user's way back to the built-in integration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import sys

from conftest import PACKAGE
import pytest

DOMAIN = "ecovacs_deebot"
OFFICIAL = "ecovacs"


@dataclass
class Entry:
    """The handful of attributes the checks read from a config entry."""

    domain: str
    title: str = ""
    data: dict = field(default_factory=dict)
    disabled_by: str | None = None
    entry_id: str = "01"


@pytest.fixture
def official(component):
    return sys.modules[f"{PACKAGE}.official"]


def core(username: str, **kwargs) -> Entry:
    return Entry(OFFICIAL, title=username, data={"username": username}, **kwargs)


def ours(username: str, **kwargs) -> Entry:
    return Entry(DOMAIN, title=username, data={"username": username}, **kwargs)


def test_account_is_normalised(official):
    """Case and padding must not decide whether two entries collide."""
    assert official.account_of(core("  Bob@Example.COM ")) == "bob@example.com"


def test_account_falls_back_to_the_title(official):
    """Older entries only carry the title, the username moved into data later."""
    entry = Entry(OFFICIAL, title="Someone@Example.com", data={})
    assert official.account_of(entry) == "someone@example.com"


def test_entry_without_any_account_is_ignored(official):
    assert official.account_of(Entry(OFFICIAL)) is None


def test_same_account_is_found(official):
    entries = [core("a@example.com"), core("b@example.com")]
    assert official.official_entry_for(entries, "B@example.com") is entries[1]


def test_other_account_is_allowed(official):
    """Owning two accounts and using both integrations is legitimate."""
    entries = [core("a@example.com")]
    assert official.official_entry_for(entries, "b@example.com") is None


def test_blank_username_never_matches(official):
    assert official.official_entry_for([core("a@example.com")], "   ") is None


def test_disabled_official_entry_is_not_a_conflict(official):
    """Turning the built-in one off is a deliberate way out, so do not complain."""
    entries = [core("a@example.com", disabled_by="user")]
    assert official.official_entry_for(entries, "a@example.com") is None


def test_conflicting_accounts_reports_only_the_overlap(official):
    mine = [ours("a@example.com"), ours("b@example.com")]
    theirs = [core("a@example.com"), core("c@example.com")]
    assert official.conflicting_accounts(mine, theirs) == ["a@example.com"]


def test_conflicting_accounts_ignore_our_disabled_entry(official):
    mine = [ours("a@example.com")]
    theirs = [core("b@example.com")]
    assert official.conflicting_accounts(mine, theirs) == []


def test_conflicting_accounts_keeps_the_title_as_written(official):
    """The message quotes the entry name, so it must look like the UI shows it."""
    mine = [ours("someone@example.com")]
    theirs = [
        Entry(
            OFFICIAL,
            title="Someone@Example.com",
            data={"username": "SOMEONE@example.com"},
        )
    ]
    assert official.conflicting_accounts(mine, theirs) == ["Someone@Example.com"]


def test_conflicting_accounts_is_deduplicated(official):
    mine = [ours("a@example.com"), ours("a@example.com")]
    theirs = [core("a@example.com"), core("A@example.com")]
    assert official.conflicting_accounts(mine, theirs) == ["a@example.com"]


def test_the_check_never_writes_to_the_other_integration(component):
    """A regression here could delete the user's only way back to the core one."""
    component_dir = component.__path__[0]
    source = (component_dir + "/official.py").replace("\\", "/")
    text = open(source, encoding="utf-8").read()
    for forbidden in ("async_remove", "async_unload", "disabled_by =", "async_delete"):
        assert forbidden not in text, f"official.py must stay read-only: {forbidden}"


def test_config_flow_aborts_on_the_official_account(component):
    flow = (component.__path__[0] + "/config_flow.py").replace("\\", "/")
    text = open(flow, encoding="utf-8").read()
    assert 'reason="official_in_use"' in text
    # The check has to run before an entry is created: once per path that can
    # get there - the credentials step, the device-verification step, and
    # reconfigure when it switches to a different username. The fourth mention
    # is the helper's own definition.
    assert text.count("_abort_if_official_uses_account(") == 4
