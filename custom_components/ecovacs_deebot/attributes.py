"""Payloads reused across state writes.

The vacuum entity exposes the rooms it can clean as a ``rooms`` attribute: room
name (slugified) mapped to the room id, or to a list of ids when two rooms end
up with the same name. Home Assistant asks for that mapping on *every* state
write - and during a cleaning run that means many times per second - while the
rooms themselves only change when a new ``RoomsEvent`` arrives.

So the expensive part (slugifying every name) lives here, keyed on the event
object it was built from, and the entity keeps one cache for its lifetime.

This module deliberately imports nothing from Home Assistant: the cache is unit
tested without it.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, Protocol

#: Key of the attribute map, matching the frontend's card.
ATTR_ROOMS = "rooms"


class RoomLike(Protocol):
    """The two fields needed from a room (``deebot_client.events.map.Room``)."""

    id: int | float
    name: str


def rooms_attributes(
    rooms: Iterable[RoomLike], slugify: Callable[[str], str]
) -> dict[str, Any]:
    """Map a room name to its id, keeping duplicate names as a list of ids."""
    attributes: dict[str, Any] = {}
    for room in rooms:
        room_name = slugify(room.name)
        current = attributes.get(room_name)
        if current is None:
            attributes[room_name] = room.id
        elif isinstance(current, list):
            current.append(room.id)
        else:
            # Two rooms with the same slugified name: keep both ids.
            attributes[room_name] = [current, room.id]
    return attributes


class RoomsAttributesCache:
    """Build the ``rooms`` mapping once per rooms event, not per state write."""

    __slots__ = ("_rooms", "_slugify", "_source")

    def __init__(self, slugify: Callable[[str], str]) -> None:
        """Store the slugify function Home Assistant's text uses."""
        self._slugify = slugify
        self._source: object = None
        self._rooms: dict[str, Any] = {}

    def rooms_for(self, source: object, rooms: Iterable[RoomLike]) -> dict[str, Any]:
        """Return the mapping for ``source``, rebuilding only when it changes.

        ``source`` is an identity, not a value: the entity passes the event
        object it holds, so a new event always rebuilds and a repeated state
        write always reuses.
        """
        if source is not self._source:
            self._source = source
            self._rooms = rooms_attributes(rooms, self._slugify)
        return self._rooms
