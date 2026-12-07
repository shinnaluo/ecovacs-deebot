"""Spot the core ``ecovacs`` component sitting on the same account.

Two integrations on one Ecovacs account do not crash: they open two MQTT
sessions, create two sets of entities for the same robot and split the long
term statistics. Neither does the user notice until the entity list is full of
``_2`` duplicates.

So the rule is: read the other integration, never touch it. A disabled or
uninstalled-but-kept entry is not a conflict - turning the core entry off is a
deliberate move, and it stays reversible.

Kept free of Home Assistant imports so the unit tests can load it directly.
"""

from __future__ import annotations

from collections.abc import Iterable
import typing

if typing.TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

#: The core component this one is a fork of.
OFFICIAL_DOMAIN = "ecovacs"

#: ``homeassistant.const.CONF_USERNAME``, spelled out for the same reason: this
#: module must import without Home Assistant installed.
CONF_USERNAME = "username"


def account_of(entry: ConfigEntry) -> str | None:
    """Return the account an entry belongs to, normalised for comparison.

    The core entry stores the username in ``data`` and repeats it as the title;
    older entries may only have one of the two.
    """
    raw = entry.data.get(CONF_USERNAME) or entry.title
    if not raw:
        return None
    return str(raw).strip().casefold()


def is_active(entry: ConfigEntry) -> bool:
    """A disabled entry holds no session, so it does not collide with us."""
    return getattr(entry, "disabled_by", None) is None


def official_entry_for(
    entries: Iterable[ConfigEntry], username: str
) -> ConfigEntry | None:
    """Return the active core entry logged into ``username``, if any."""
    wanted = username.strip().casefold()
    if not wanted:
        return None
    for entry in entries:
        if is_active(entry) and account_of(entry) == wanted:
            return entry
    return None


def conflicting_accounts(
    own: Iterable[ConfigEntry], official: Iterable[ConfigEntry]
) -> list[str]:
    """Return the account names claimed by both integrations.

    Titles are returned as written, because the message shown to the user
    should look like the entry they see in the UI.
    """
    mine = {name for entry in own if (name := account_of(entry))}
    found: dict[str, str] = {}
    for entry in official:
        if not is_active(entry):
            continue
        name = account_of(entry)
        if name and name in mine and name not in found:
            found[name] = entry.title or name
    return sorted(found.values(), key=str.casefold)
