"""The vacuum's ``rooms`` attribute is built once per rooms event.

Home Assistant asks for entity attributes on every state write, and a cleaning
robot writes state several times a second. The rooms it exposes only change when
a new ``RoomsEvent`` arrives, so rebuilding the mapping every write is pure
repetition - these tests pin down that it no longer happens.
"""

from __future__ import annotations

import importlib

from conftest import PACKAGE


class Room:
    """Stand-in for ``deebot_client.events.map.Room``."""

    def __init__(self, room_id: int, name: str) -> None:
        self.id = room_id
        self.name = name


class RoomsEvent:
    """Stand-in for ``deebot_client.events.RoomsEvent``."""

    def __init__(self, *rooms: Room) -> None:
        self.rooms = list(rooms)


def _attributes():
    return importlib.import_module(f"{PACKAGE}.attributes")


def _slugify(name: str) -> str:
    return name.lower().replace(" ", "_")


def test_names_are_slugified_and_ids_kept(component):
    attrs = _attributes()
    rooms = [Room(1, "Living Room"), Room(2, "Kitchen")]

    assert attrs.rooms_attributes(rooms, _slugify) == {
        "living_room": 1,
        "kitchen": 2,
    }


def test_duplicate_names_keep_every_id(component):
    """Two rooms can slugify to the same name; silently dropping one loses a room."""
    attrs = _attributes()
    rooms = [Room(2, "Kitchen"), Room(3, "Kitchen")]

    assert attrs.rooms_attributes(rooms, _slugify) == {"kitchen": [2, 3]}


def test_empty_rooms(component):
    assert _attributes().rooms_attributes([], _slugify) == {}


def test_cache_builds_once_per_event(component):
    attrs = _attributes()
    calls: list[str] = []

    def counting_slugify(name: str) -> str:
        calls.append(name)
        return _slugify(name)

    cache = attrs.RoomsAttributesCache(counting_slugify)
    event = RoomsEvent(Room(1, "Living Room"))

    for _ in range(5):
        assert cache.rooms_for(event, event.rooms) == {"living_room": 1}

    assert calls == ["Living Room"], "the mapping was rebuilt between writes"


def test_cache_rebuilds_on_a_new_event(component):
    attrs = _attributes()
    cache = attrs.RoomsAttributesCache(_slugify)

    first = RoomsEvent(Room(1, "Living Room"))
    before = cache.rooms_for(first, first.rooms)

    second = RoomsEvent(Room(1, "Living Room"), Room(2, "Hall"))
    after = cache.rooms_for(second, second.rooms)

    assert after == {"living_room": 1, "hall": 2}
    assert before == {"living_room": 1}, "the previous mapping must stay untouched"
