"""Layered configuration loading.

Precedence, lowest to highest:

1. built-in defaults (``config.schema``)
2. user file  ``$XDG_CONFIG_HOME/airogue/config.yaml`` (``~/.config/airogue/config.yaml``)
3. project file ``./airogue.yaml``
4. explicit file: ``--config PATH`` or ``$AIROGUE_CONFIG``
5. environment ``AIROGUE_<SECTION>__<KEY>=value`` (value parsed as YAML)
6. explicit overrides, e.g. ``--set llm.provider=acp``

String values may reference the environment with ``${VAR}`` / ``${VAR:-default}``.
``.env`` files (``./.env``, ``~/.airogue.env``) are loaded first without
overriding variables that are already set.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

import yaml
from pydantic import ValidationError

from .schema import AppConfig

ENV_PREFIX = "AIROGUE_"
_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


class ConfigError(ValueError):
    """Raised for unreadable files, bad overrides or schema violations."""


def user_config_path(env: Optional[Mapping[str, str]] = None) -> Path:
    env = os.environ if env is None else env
    base = env.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "airogue" / "config.yaml"


def config_search_paths(
    explicit: Optional[str] = None,
    cwd: Optional[Path] = None,
    env: Optional[Mapping[str, str]] = None,
) -> list[Path]:
    """Config files that apply, lowest precedence first (existing or not)."""
    env = os.environ if env is None else env
    cwd = cwd or Path.cwd()
    paths = [user_config_path(env), cwd / "airogue.yaml"]
    chosen = explicit or env.get(ENV_PREFIX + "CONFIG")
    if chosen:
        paths.append(Path(chosen).expanduser())
    return paths


def load_env_file(path: Path, env: Optional[dict[str, str]] = None) -> None:
    """Load ``KEY=VALUE`` lines; never overrides variables that are already set."""
    target = os.environ if env is None else env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, value = line.split("=", 1)
        target.setdefault(key.strip(), value.strip().strip("\"'"))


def load_env_files(extra: Iterable[str] = (), cwd: Optional[Path] = None) -> None:
    cwd = cwd or Path.cwd()
    candidates = [cwd / ".env", Path.home() / ".airogue.env", *(Path(p).expanduser() for p in extra)]
    for path in candidates:
        if path.is_file():
            load_env_file(path)


def _deep_merge(base: dict[str, Any], top: Mapping[str, Any]) -> dict[str, Any]:
    for key, value in top.items():
        if isinstance(value, Mapping) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def _read_yaml(path: Path, required: bool) -> dict[str, Any]:
    if not path.is_file():
        if required:
            raise ConfigError(f"config file not found: {path}")
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: top level must be a mapping")
    return data


def _nested(path_parts: list[str], value: Any) -> dict[str, Any]:
    for part in reversed(path_parts):
        value = {part: value}
    return value


def parse_assignment(text: str) -> dict[str, Any]:
    """``llm.acp.model=opus`` -> ``{"llm": {"acp": {"model": "opus"}}}``."""
    if "=" not in text:
        raise ConfigError(f"override must look like section.key=value, got {text!r}")
    key, raw = text.split("=", 1)
    parts = [p for p in key.strip().split(".") if p]
    if not parts:
        raise ConfigError(f"empty key in override {text!r}")
    try:
        value = yaml.safe_load(raw)
    except yaml.YAMLError:
        value = raw
    return _nested(parts, value)


def _env_overrides(env: Mapping[str, str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name, raw in env.items():
        if not name.startswith(ENV_PREFIX) or name == ENV_PREFIX + "CONFIG" or "__" not in name:
            continue
        parts = [p.lower() for p in name[len(ENV_PREFIX):].split("__") if p]
        try:
            value = yaml.safe_load(raw)
        except yaml.YAMLError:
            value = raw
        _deep_merge(result, _nested(parts, value))
    return result


def _expand(value: Any, env: Mapping[str, str]) -> Any:
    if isinstance(value, str):
        return _VAR.sub(lambda m: env.get(m.group(1), m.group(2) if m.group(2) is not None else ""), value)
    if isinstance(value, list):
        return [_expand(v, env) for v in value]
    if isinstance(value, dict):
        return {k: _expand(v, env) for k, v in value.items()}
    return value


def load_config(
    path: Optional[str] = None,
    overrides: Iterable[str] = (),
    env: Optional[Mapping[str, str]] = None,
    cwd: Optional[Path] = None,
    load_dotenv: bool = True,
) -> AppConfig:
    """Build the effective :class:`AppConfig` (see module docstring for layering)."""
    if load_dotenv and env is None:
        load_env_files(cwd=cwd)
    env = os.environ if env is None else env

    merged: dict[str, Any] = {}
    explicit = path or env.get(ENV_PREFIX + "CONFIG")
    for candidate in config_search_paths(path, cwd, env):
        _deep_merge(merged, _read_yaml(candidate, required=bool(explicit) and candidate == Path(explicit).expanduser()))
    _deep_merge(merged, _env_overrides(env))
    for assignment in overrides:
        _deep_merge(merged, parse_assignment(assignment))
    try:
        return AppConfig.model_validate(_expand(merged, env))
    except ValidationError as exc:
        raise ConfigError(f"invalid configuration:\n{exc}") from exc


EXAMPLE_CONFIG = """\
# AiRogue configuration. Every key is optional; defaults are shown.
# Layers (later wins): ~/.config/airogue/config.yaml < ./airogue.yaml
#   < --config/$AIROGUE_CONFIG < $AIROGUE_<SECTION>__<KEY> < --set section.key=value
llm:
  provider: offline            # offline | openai | acp
  model: gpt-4.1-nano-2025-04-14
  temperature: 1.0
  api_key_env: OPENAI_API_KEY  # name of the env var; keep the key itself out of this file
  acp:
    command: [claude-agent-acp]
    path_prepend: []           # e.g. ["/opt/node/bin"] if `node` is not on PATH
    mode: default              # `auto`/`bypassPermissions` would run tools without asking!
    permission_policy: reject  # world generation never needs tools
    # model: sonnet
game:
  world_source: auto           # auto | file | generate | offline
  world_file: world_model.json
  # seed: 1234
  map_width: 60
  map_height: 30
  item_count: 20
server:
  host: 127.0.0.1              # or an IP, `tailscale`, `all`
  port: 8765
  # auth_token: ${AIROGUE_TOKEN}
client:
  tileset: data/Alloy_curses_12x12.png
logging:
  level: INFO
"""
