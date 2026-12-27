"""Decide where the world content comes from and load/save it."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from pydantic import ValidationError

from config import AppConfig
from llm.models import WorldModel
from llm.offline import sample_world

logger = logging.getLogger(__name__)


class WorldSourceError(RuntimeError):
    """The requested world source is unusable."""


def load_world_file(path: Path) -> WorldModel:
    try:
        return WorldModel.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise WorldSourceError(f"cannot load world file {path}: {exc}") from exc


def save_world_file(model: WorldModel, path: Path) -> None:
    path.write_text(model.model_dump_json(indent=2), encoding="utf-8")


def generate_world_model(config: AppConfig) -> WorldModel:
    """Run the configured LLM backend and return a new world."""
    if config.llm.provider == "offline":
        raise WorldSourceError("llm.provider is 'offline'; set it to 'openai' or 'acp' to generate a world")
    from llm.generators.world_generator import WorldGenerator

    generator = WorldGenerator(settings=config.llm)
    try:
        return generator.generate()
    finally:
        generator.close()


def resolve_world_model(config: AppConfig) -> WorldModel:
    """Return the world selected by ``game.world_source`` (see ``GameSettings``)."""
    source = config.game.world_source
    path = Path(config.game.world_file)
    if source == "offline":
        return sample_world()
    if source == "file":
        return load_world_file(path)
    if source == "generate":
        model = generate_world_model(config)
        save_world_file(model, path)
        return model
    # auto
    if path.is_file():
        return load_world_file(path)
    if config.llm.provider != "offline":
        logger.info("no %s; generating a world with provider %s", path, config.llm.provider)
        model = generate_world_model(config)
        save_world_file(model, path)
        return model
    return sample_world()
