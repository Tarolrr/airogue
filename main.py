#!/usr/bin/env python3
"""Local TCOD client. Start with ``python main.py`` (see ``--help``)."""
from __future__ import annotations

import argparse
import sys
from random import Random
from typing import Optional, Sequence

import tcod.console
import tcod.context
import tcod.event
import tcod.tileset

import g
import game.states
import game.world_tools
from config import AppConfig, ConfigError, load_config
from game.world_source import WorldSourceError, resolve_world_model


def main(config: Optional[AppConfig] = None) -> None:
    """Open the window and run the main loop until the window is closed."""
    config = config or load_config()
    tileset = tcod.tileset.load_tilesheet(
        config.client.tileset, columns=16, rows=16, charmap=tcod.tileset.CHARMAP_CP437
    )
    tcod.tileset.procedural_block_elements(tileset=tileset)
    console = tcod.console.Console(config.client.columns, config.client.rows)
    state = game.states.InGame()
    g.world = game.world_tools.new_world(resolve_world_model(config), config.game, Random(config.game.seed))
    with tcod.context.new(console=console, tileset=tileset) as g.context:
        while True:  # Main loop
            console.clear()  # Clear the console before any drawing
            state.on_draw(console)  # Draw the current state
            g.context.present(console)  # Render the console to the window and show it
            for event in tcod.event.wait():  # Blocks until pending events exist
                if config.client.debug_events:
                    print(event)
                state.on_event(event)  # Dispatch events to the state


def cli(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="AiRogue local window client")
    parser.add_argument("--config", help="path to a config file")
    parser.add_argument("--set", dest="overrides", action="append", default=[], metavar="KEY=VALUE")
    args = parser.parse_args(argv)
    try:
        main(load_config(args.config, args.overrides))
    except (ConfigError, WorldSourceError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except SystemExit as exc:
        return int(exc.code or 0)
    return 0


if __name__ == "__main__":
    sys.exit(cli())
