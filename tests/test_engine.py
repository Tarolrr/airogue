"""Headless game rules, map generation and world sources."""
import json
from random import Random

import pytest

from config import AppConfig, GameSettings
from game.engine import GameSession
from game.mapgen import generate_walls, reachable_cells
from game.protocol import MoveCommand, WaitCommand
from game.tags import IsItem, IsWall, OnMap
from game.world_source import WorldSourceError, resolve_world_model
from game.world_tools import new_world
from llm.models import Item, WorldModel
from llm.offline import sample_world


def make_session(**kw) -> GameSession:
    settings = GameSettings(seed=kw.pop("seed", 1), **kw)
    return GameSession(new_world(sample_world(), settings))


def test_map_is_enclosed_and_items_are_reachable():
    session = make_session(item_count=30)
    snap = session.snapshot()
    walls = {(c.x, c.y) for c in snap.cells if c.ch == "#"}
    assert all((x, y) in walls for x in range(snap.width) for y in (0, snap.height - 1))
    reachable = reachable_cells(snap.width, snap.height, walls, snap.player)
    items = [(c.x, c.y) for c in snap.cells if c.ch not in "#@"]
    assert len(items) == 30 and set(items) <= reachable


def test_generated_walls_leave_no_unreachable_floor():
    walls = generate_walls(40, 20, 0.25, Random(5), (20, 10))
    floor = {(x, y) for x in range(40) for y in range(20)} - walls
    assert reachable_cells(40, 20, walls, (20, 10)) == floor


def test_same_seed_gives_same_world():
    assert make_session(seed=9).snapshot().cells == make_session(seed=9).snapshot().cells
    assert make_session(seed=9).snapshot().cells != make_session(seed=10).snapshot().cells


def test_move_changes_position_and_turn():
    session = make_session(wall_density=0.0)
    x, y = session.snapshot().player
    assert session.move(1, 0)
    snap = session.snapshot()
    assert snap.player == (x + 1, y) and snap.turn == 1


def test_walking_into_a_wall_is_blocked_without_spending_a_turn():
    session = make_session(wall_density=0.0)
    for _ in range(60):
        session.move(0, -1)
    snap = session.snapshot()
    assert snap.player[1] == 1  # stopped below the border wall
    turn = snap.turn
    assert session.move(0, -1) is False
    assert session.snapshot().turn == turn
    assert "wall" in session.snapshot().messages[-1]


def test_invalid_step_sizes_raise():
    session = make_session()
    for bad in ((0, 0), (2, 0), (1, -3)):
        with pytest.raises(ValueError):
            session.move(*bad)


def test_picking_up_items_and_winning():
    session = make_session(wall_density=0.0, item_count=3)
    world = session.world
    items = list(world.Q.all_of(tags=[IsItem, OnMap]))
    assert len(items) == 3
    from game.components import Position

    for item in items:  # teleport the player onto each item, one step at a time
        target = item.components[Position]
        session.player.components[Position] = Position(target.x - 1, target.y)
        assert session.move(1, 0)
    snap = session.snapshot()
    assert snap.items_collected == 3 and snap.finished
    assert "You win" in snap.messages[-1]
    assert not list(world.Q.all_of(tags=[IsItem, OnMap]))
    assert session.move(1, 0) is False  # the game is over


def test_wait_passes_a_turn_and_bumps_version():
    session = make_session()
    v = session.version
    session.apply(WaitCommand(type="wait"))
    assert session.snapshot().turn == 1 and session.version == v + 1


def test_apply_move_command_object():
    session = make_session(wall_density=0.0)
    x, _ = session.snapshot().player
    session.apply(MoveCommand(type="move", dx=-1, dy=0))
    assert session.snapshot().player[0] == x - 1


def test_message_log_is_bounded():
    session = make_session(message_log_size=3, wall_density=0.0)
    for _ in range(40):
        session.move(0, -1)
    assert len(session.snapshot().messages) == 3


def test_snapshot_contains_world_lore():
    snap = make_session().snapshot()
    assert snap.title == sample_world().title and snap.mechanics and snap.plot


def test_walls_have_tags():
    session = make_session()
    assert any(session.world.Q.all_of(tags=[IsWall]))


def test_item_symbol_is_normalised():
    assert Item(name="a", description="b", ascii_symbol="").ascii_symbol == "?"
    assert Item(name="a", description="b", ascii_symbol="xyz").ascii_symbol == "x"
    assert Item(name="a", description="b", ascii_symbol="é").ascii_symbol == "?"


# --- world sources ----------------------------------------------------------------------

def cfg(tmp_path, **game):
    config = AppConfig()
    config.game.world_file = str(tmp_path / "w.json")
    for k, v in game.items():
        setattr(config.game, k, v)
    return config


def test_auto_without_file_and_llm_uses_sample(tmp_path):
    assert resolve_world_model(cfg(tmp_path)).title == sample_world().title


def test_auto_prefers_existing_file(tmp_path):
    custom = sample_world().model_copy(update={"title": "Custom"})
    (tmp_path / "w.json").write_text(custom.model_dump_json())
    assert resolve_world_model(cfg(tmp_path)).title == "Custom"
    assert resolve_world_model(cfg(tmp_path, world_source="offline")).title == sample_world().title


def test_corrupt_world_file_is_a_clear_error(tmp_path):
    (tmp_path / "w.json").write_text("{not json")
    with pytest.raises(WorldSourceError, match="cannot load"):
        resolve_world_model(cfg(tmp_path))
    (tmp_path / "w.json").write_text(json.dumps({"theme": "x"}))
    with pytest.raises(WorldSourceError):
        resolve_world_model(cfg(tmp_path, world_source="file"))


def test_generate_with_offline_provider_is_refused(tmp_path):
    with pytest.raises(WorldSourceError, match="offline"):
        resolve_world_model(cfg(tmp_path, world_source="generate"))


def test_auto_generates_and_saves_when_provider_configured(tmp_path, monkeypatch):
    import game.world_source as ws

    config = cfg(tmp_path)
    config.llm.provider = "acp"
    generated = sample_world().model_copy(update={"title": "Generated"})
    monkeypatch.setattr(ws, "generate_world_model", lambda c: generated)
    assert resolve_world_model(config).title == "Generated"
    assert WorldModel.model_validate_json((tmp_path / "w.json").read_text()).title == "Generated"
