"""Collection of common components."""
from __future__ import annotations

from typing import Final

import attrs
import tcod.ecs.callbacks
from tcod.ecs import Entity


@attrs.define(frozen=True)
class Position:
    """An entities position."""

    x: int
    y: int

    def __add__(self, direction: tuple[int, int]) -> Position:
        """Add a vector to this position."""
        x, y = direction
        return self.__class__(self.x + x, self.y + y)


@tcod.ecs.callbacks.register_component_changed(component=Position)
def on_position_changed(entity: Entity, old: Position | None, new: Position | None) -> None:
    """Mirror position components as a tag."""
    if old == new:
        return
    if old is not None:
        entity.tags.discard(old)
    if new is not None:
        entity.tags.add(new)


@attrs.define(frozen=True)
class Graphic:
    """An entities icon and color."""

    ch: int = ord("!")
    fg: tuple[int, int, int] = (255, 255, 255)


Gold: Final = ("Gold", int)
"""Amount of gold."""

Description: Final = ("Description", str)
"""Description of an entity"""

Name: Final = ("Name", str)
"""Name of an entity"""


@attrs.define
class MessageLog:
    """Most recent game messages, newest last (singleton on ``world[None]``)."""

    lines: list[str] = attrs.Factory(list)
    limit: int = 8

    def add(self, text: str) -> None:
        self.lines.append(text)
        del self.lines[: -self.limit]


@attrs.define
class Inventory:
    """Names and descriptions of collected items (on the player)."""

    items: list[tuple[str, str]] = attrs.Factory(list)


@attrs.define(frozen=True)
class WorldInfo:
    """Static lore of the loaded world (singleton on ``world[None]``)."""

    title: str = "AiRogue"
    theme: str = ""
    plot: str = ""
    mechanics: tuple[str, ...] = ()


@attrs.define
class Progress:
    """Turn counter and completion state (singleton on ``world[None]``)."""

    turn: int = 0
    total_items: int = 0
    width: int = 80
    height: int = 50
    finished: bool = False
