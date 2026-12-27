"""Build a playable ECS world from a :class:`WorldModel`."""
from __future__ import annotations

from random import Random
from typing import Optional

from tcod.ecs import Registry

from config import GameSettings
from game.components import (
    Description,
    Graphic,
    Inventory,
    MessageLog,
    Name,
    Position,
    Progress,
    WorldInfo,
)
from game.mapgen import generate_walls
from game.tags import IsActor, IsItem, IsPlayer, IsWall, OnMap
from llm.models import WorldModel
from llm.offline import sample_world

ITEM_COLOR = (255, 255, 0)
WALL_COLOR = (110, 110, 130)


def new_world(
    world_model: Optional[WorldModel] = None,
    settings: Optional[GameSettings] = None,
    rng: Optional[Random] = None,
) -> Registry:
    """Return a fresh world: walled map, player, and items taken from ``world_model``.

    Falls back to the built-in sample world when ``world_model`` is omitted.
    Items are placed only on cells the player can reach.
    """
    settings = settings or GameSettings()
    world_model = world_model or sample_world()
    rng = rng or Random(settings.seed)
    width, height = settings.map_width, settings.map_height

    world = Registry()
    world[None].components[Random] = rng
    start = (width // 2, height // 2)

    walls = generate_walls(width, height, settings.wall_density, rng, start)
    for x, y in sorted(walls):
        wall = world[object()]
        wall.components[Position] = Position(x, y)
        wall.components[Graphic] = Graphic(ord("#"), fg=WALL_COLOR)
        wall.tags |= {IsWall, OnMap}

    player = world[object()]
    player.components[Position] = Position(*start)
    player.components[Graphic] = Graphic(ord("@"))
    player.components[Name] = "You"
    player.components[Inventory] = Inventory()
    player.tags |= {IsPlayer, IsActor, OnMap}

    free = [(x, y) for x in range(1, width - 1) for y in range(1, height - 1) if (x, y) not in walls and (x, y) != start]
    rng.shuffle(free)
    templates = world_model.items.items
    count = min(settings.item_count, len(free)) if templates else 0
    for index in range(count):
        template = templates[index % len(templates)] if index < len(templates) else rng.choice(templates)
        item = world[object()]
        item.components[Position] = Position(*free[index])
        item.components[Graphic] = Graphic(ord(template.ascii_symbol), fg=ITEM_COLOR)
        item.components[Name] = template.name
        item.components[Description] = template.description
        item.tags |= {IsItem, OnMap}

    mechanics = tuple(f"{m.name}: {m.description}" for m in world_model.mechanics.mechanics)
    world[None].components[WorldInfo] = WorldInfo(world_model.title, world_model.theme, world_model.plot, mechanics)
    world[None].components[Progress] = Progress(total_items=count, width=width, height=height)
    log = world[None].components[MessageLog] = MessageLog(limit=settings.message_log_size)
    log.add(f"{world_model.title}. Collect all {count} items.")
    return world
