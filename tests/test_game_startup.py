"""Smoke tests for the real game loop without a graphical display or LLM."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
import tcod.console
import tcod.ecs
import tcod.event

import g
import main
from config import AppConfig
from game.components import Graphic, Position
from game.states import InGame
from game.tags import IsPlayer, OnMap


class RecordingContext:
    """Offscreen context double which observes context-manager cleanup."""

    def __init__(self, console: tcod.console.Console, *, present_error: Exception | None = None) -> None:
        self.console = console
        self.present_error = present_error
        self.entered = False
        self.exited = False
        self.presented = False

    def __enter__(self) -> RecordingContext:
        self.entered = True
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> bool:
        self.exited = True
        return False

    def present(self, console: tcod.console.Console) -> None:
        self.presented = True
        assert console is self.console
        assert console.rgb["ch"][9, 7] == ord("X")
        if self.present_error is not None:
            raise self.present_error


@pytest.fixture
def game_world() -> tcod.ecs.Registry:
    """Return a minimal real registry; world loading is intentionally excluded."""
    world = tcod.ecs.Registry()
    player = world["player"]
    player.components[Position] = Position(0, 0)
    player.tags.add(IsPlayer)

    visible = world["visible"]
    visible.components[Position] = Position(7, 9)
    visible.components[Graphic] = Graphic(ord("X"))
    visible.tags.add(OnMap)
    return world


@pytest.fixture(autouse=True)
def restore_globals() -> Iterator[None]:
    """Do not leak mutable application state into other tests."""
    old_world = getattr(g, "world", None)
    old_context = getattr(g, "context", None)
    had_world = hasattr(g, "world")
    had_context = hasattr(g, "context")
    yield
    if had_world:
        g.world = old_world
    elif hasattr(g, "world"):
        del g.world
    if had_context:
        g.context = old_context
    elif hasattr(g, "context"):
        del g.context


def test_main_draws_a_frame_and_releases_context_on_quit(monkeypatch, game_world) -> None:
    """The production entry point draws, dispatches Quit, and cleans up."""
    console = tcod.console.Console(80, 50)
    context = RecordingContext(console)
    calls = 0

    def new_world(*args: Any, **kwargs: Any) -> tcod.ecs.Registry:
        nonlocal calls
        calls += 1
        return game_world

    monkeypatch.setattr(main, "resolve_world_model", lambda config: None)
    monkeypatch.setattr(main.game.world_tools, "new_world", new_world)
    monkeypatch.setattr(main.tcod.console, "Console", lambda width, height: console)
    monkeypatch.setattr(main.tcod.tileset, "load_tilesheet", lambda *args, **kwargs: object())
    monkeypatch.setattr(main.tcod.tileset, "procedural_block_elements", lambda **kwargs: None)
    monkeypatch.setattr(main.tcod.context, "new", lambda **kwargs: context)
    event_batches = iter(((tcod.event.Quit(),),))

    def wait() -> Iterator[tcod.event.Event]:
        try:
            return iter(next(event_batches))
        except StopIteration as error:
            raise AssertionError("event queue unexpectedly exhausted") from error

    monkeypatch.setattr(main.tcod.event, "wait", wait)

    with pytest.raises(SystemExit):
        main.main(AppConfig())

    assert calls == 1
    assert context.entered
    assert context.presented
    assert context.exited
    assert g.world is game_world


def test_main_releases_context_when_present_fails(monkeypatch, game_world) -> None:
    """Rendering failures propagate but still execute the context cleanup."""
    console = tcod.console.Console(80, 50)
    error = RuntimeError("present failed")
    context = RecordingContext(console, present_error=error)
    monkeypatch.setattr(main, "resolve_world_model", lambda config: None)
    monkeypatch.setattr(main.game.world_tools, "new_world", lambda *args, **kwargs: game_world)
    monkeypatch.setattr(main.tcod.console, "Console", lambda width, height: console)
    monkeypatch.setattr(main.tcod.tileset, "load_tilesheet", lambda *args, **kwargs: object())
    monkeypatch.setattr(main.tcod.tileset, "procedural_block_elements", lambda **kwargs: None)
    monkeypatch.setattr(main.tcod.context, "new", lambda **kwargs: context)

    with pytest.raises(RuntimeError, match="present failed"):
        main.main(AppConfig())

    assert context.exited


def test_quit_does_not_query_an_incomplete_registry(game_world) -> None:
    """Quit remains reliable even if the registry has multiple entities."""
    game_world["another entity"]
    g.world = game_world

    with pytest.raises(SystemExit):
        InGame().on_event(tcod.event.Quit())


def test_real_world_keys_move_player_and_draw_status() -> None:
    """Real generated world + real InGame: keys change state, the frame shows map and status."""
    from config import GameSettings
    from game.engine import GameSession
    from game.world_tools import new_world

    g.world = new_world(settings=GameSettings(seed=3, wall_density=0.0))
    state = InGame()
    before = GameSession(g.world).snapshot().player

    def key(sym: tcod.event.KeySym) -> tcod.event.KeyDown:
        return tcod.event.KeyDown(scancode=0, sym=sym, mod=tcod.event.Modifier(0))

    state.on_event(key(tcod.event.KeySym.RIGHT))
    state.on_event(key(tcod.event.KeySym.j))
    state.on_event(key(tcod.event.KeySym.PERIOD))
    snap = GameSession(g.world).snapshot()
    assert snap.player == (before[0] + 1, before[1] + 1) and snap.turn == 3

    console = tcod.console.Console(80, 50)
    state.on_draw(console)
    assert console.rgb["ch"][snap.player[1], snap.player[0]] == ord("@")
    assert console.rgb["ch"][0, 0] == ord("#")  # border wall
    bottom = "".join(chr(c) for c in console.rgb["ch"][49])
    assert "turn 3" in bottom and f"items 0/{snap.items_total}" in bottom

    with pytest.raises(SystemExit):
        state.on_event(key(tcod.event.KeySym.ESCAPE))
