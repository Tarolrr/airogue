"""TCOD game states: translate input events to engine commands and draw snapshots."""
from __future__ import annotations

from typing import Final

import attrs
import tcod.console
import tcod.event
from tcod.event import KeySym

import g
from game.engine import GameSession

DIRECTION_KEYS: Final = {
    # Arrow keys
    KeySym.LEFT: (-1, 0),
    KeySym.RIGHT: (1, 0),
    KeySym.UP: (0, -1),
    KeySym.DOWN: (0, 1),
    # Arrow key diagonals
    KeySym.HOME: (-1, -1),
    KeySym.END: (-1, 1),
    KeySym.PAGEUP: (1, -1),
    KeySym.PAGEDOWN: (1, 1),
    # Keypad
    KeySym.KP_4: (-1, 0),
    KeySym.KP_6: (1, 0),
    KeySym.KP_8: (0, -1),
    KeySym.KP_2: (0, 1),
    KeySym.KP_7: (-1, -1),
    KeySym.KP_1: (-1, 1),
    KeySym.KP_9: (1, -1),
    KeySym.KP_3: (1, 1),
    # VI keys
    KeySym.h: (-1, 0),
    KeySym.l: (1, 0),
    KeySym.k: (0, -1),
    KeySym.j: (0, 1),
    KeySym.y: (-1, -1),
    KeySym.b: (-1, 1),
    KeySym.u: (1, -1),
    KeySym.n: (1, 1),
}

FLOOR_FG: Final = (50, 50, 60)
STATUS_ROWS: Final = 6


@attrs.define(eq=False)
class InGame:
    """Primary in-game state."""

    def on_event(self, event: tcod.event.Event) -> None:
        """Handle events for the in-game state."""
        # Closing the window must not depend on a complete game registry, so it
        # is handled before any query that could fail.
        if isinstance(event, tcod.event.Quit):
            raise SystemExit()
        if isinstance(event, tcod.event.KeyDown):
            if event.sym == KeySym.ESCAPE:
                raise SystemExit()
            if event.sym in DIRECTION_KEYS:
                GameSession(g.world).move(*DIRECTION_KEYS[event.sym])
            elif event.sym in (KeySym.PERIOD, KeySym.KP_5, KeySym.SPACE):
                GameSession(g.world).wait()

    def on_draw(self, console: tcod.console.Console) -> None:
        """Draw the map, then the message log and status line at the bottom."""
        snap = GameSession(g.world).snapshot()
        map_rows = max(1, console.height - STATUS_ROWS)
        for y in range(min(snap.height, map_rows)):
            for x in range(min(snap.width, console.width)):
                console.rgb[["ch", "fg"]][y, x] = ord("."), FLOOR_FG
        for cell in snap.cells:
            if 0 <= cell.x < console.width and 0 <= cell.y < map_rows:
                console.rgb[["ch", "fg"]][cell.y, cell.x] = ord(cell.ch), cell.fg

        lines = snap.messages[-(STATUS_ROWS - 1):]
        for i, text in enumerate(lines):
            console.print(x=0, y=console.height - STATUS_ROWS + i, string=text[: console.width], fg=(200, 200, 200))
        status = f"{snap.title} | turn {snap.turn} | items {snap.items_collected}/{snap.items_total}"
        if snap.finished:
            status += " | COMPLETE (Esc to quit)"
        console.print(x=0, y=console.height - 1, string=status[: console.width], fg=(255, 255, 255), bg=(40, 40, 70))
