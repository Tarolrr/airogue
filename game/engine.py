"""Headless game rules.

``GameSession`` is the only place where game state changes.  The TCOD window
and the web server both call it, so behaviour is identical everywhere and the
rules are testable without a display.
"""
from __future__ import annotations

from tcod.ecs import Entity, Registry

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
from game.protocol import Cell, Command, MoveCommand, Snapshot, WaitCommand
from game.tags import IsItem, IsPlayer, IsWall, OnMap


class GameSession:
    """Rules and queries over one world registry."""

    def __init__(self, world: Registry) -> None:
        self.world = world
        self.version = 0

    # -- queries ---------------------------------------------------------
    @property
    def player(self) -> Entity:
        (player,) = self.world.Q.all_of(tags=[IsPlayer])
        return player

    @property
    def progress(self) -> Progress:
        return self.world[None].components.setdefault(Progress, Progress())

    @property
    def log(self) -> MessageLog:
        return self.world[None].components.setdefault(MessageLog, MessageLog())

    # -- commands --------------------------------------------------------
    def apply(self, command: Command) -> None:
        if isinstance(command, MoveCommand):
            self.move(command.dx, command.dy)
        elif isinstance(command, WaitCommand):
            self.wait()

    def wait(self) -> None:
        if self.progress.finished:
            return
        self.progress.turn += 1
        self.version += 1

    def move(self, dx: int, dy: int) -> bool:
        """Move the player by one step; returns ``False`` if blocked (no turn passes)."""
        progress = self.progress
        if progress.finished:
            return False
        if (dx, dy) == (0, 0) or max(abs(dx), abs(dy)) > 1:
            raise ValueError(f"a move is one step in 8 directions, got ({dx}, {dy})")
        player = self.player
        target = player.components[Position] + (dx, dy)
        if not (0 <= target.x < progress.width and 0 <= target.y < progress.height):
            return False
        if any(self.world.Q.all_of(tags=[target, IsWall])):
            self.log.add("You bump into a wall.")
            self.version += 1
            return False

        player.components[Position] = target
        progress.turn += 1
        self._pick_up(player, target)
        self.version += 1
        return True

    def _pick_up(self, player: Entity, position: Position) -> None:
        inventory = player.components.setdefault(Inventory, Inventory())
        for item in list(self.world.Q.all_of(tags=[position, IsItem, OnMap])):
            name = item.components.get(Name, "something")
            description = item.components.get(Description, "")
            item.tags.discard(OnMap)
            inventory.items.append((name, description))
            self.log.add(f"You pick up {name}: {description}" if description else f"You pick up {name}.")
        progress = self.progress
        if progress.total_items and len(inventory.items) >= progress.total_items and not progress.finished:
            progress.finished = True
            self.log.add("You have all the relics. The crypt falls silent. You win!")

    # -- rendering data --------------------------------------------------
    def snapshot(self) -> Snapshot:
        progress = self.progress
        info = self.world[None].components.get(WorldInfo, WorldInfo())
        cells: list[Cell] = []
        player_cell: Cell | None = None
        for entity in self.world.Q.all_of(components=[Position, Graphic], tags=[OnMap]):
            pos, graphic = entity.components[Position], entity.components[Graphic]
            cell = Cell(x=pos.x, y=pos.y, ch=chr(graphic.ch), fg=graphic.fg)
            if IsPlayer in entity.tags:
                player_cell = cell
            else:
                cells.append(cell)
        cells.sort(key=lambda c: (c.y, c.x))  # deterministic output
        if player_cell is not None:
            cells.append(player_cell)  # drawn last, i.e. on top
        inventory = self._inventory_names()
        return Snapshot(
            width=progress.width,
            height=progress.height,
            cells=cells,
            player=(player_cell.x, player_cell.y) if player_cell else (0, 0),
            title=info.title,
            theme=info.theme,
            plot=info.plot,
            mechanics=list(info.mechanics),
            messages=list(self.log.lines),
            inventory=inventory,
            turn=progress.turn,
            items_total=progress.total_items,
            items_collected=len(inventory),
            finished=progress.finished,
            version=self.version,
        )

    def _inventory_names(self) -> list[str]:
        for player in self.world.Q.all_of(tags=[IsPlayer]):
            inv = player.components.get(Inventory)
            return [name for name, _ in inv.items] if inv else []
        return []
