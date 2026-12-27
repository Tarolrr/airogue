"""Typed configuration schema for AiRogue.

Every tunable lives in exactly one of these models.  Unknown keys are rejected
(``extra="forbid"``) so that a typo in a config file fails loudly instead of
being silently ignored.
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class ACPSettings(_Section):
    """How to launch and talk to an Agent Client Protocol agent."""

    command: list[str] = Field(
        default_factory=lambda: ["claude-agent-acp"],
        description="Executable and arguments of the ACP agent (spoken over stdio).",
    )
    env: dict[str, str] = Field(default_factory=dict, description="Extra environment for the agent.")
    path_prepend: list[str] = Field(
        default_factory=list,
        description="Directories prepended to PATH for the agent (e.g. where `node` lives).",
    )
    cwd: Optional[str] = Field(
        default=None,
        description="Working directory of agent sessions. Default: a private empty temp directory.",
    )
    model: Optional[str] = Field(default=None, description="Agent model id to select via session config options.")
    mode: Optional[str] = Field(
        default="default",
        description="Agent session mode. `default` makes the agent ask before using tools (which "
        "`permission_policy` then rejects). Agent defaults such as `auto` run tools WITHOUT asking.",
    )
    permission_policy: Literal["reject", "allow"] = Field(
        default="reject",
        description="Answer to agent tool-permission requests. World generation is text only: keep `reject`.",
    )
    startup_timeout: float = Field(default=60.0, gt=0, description="Seconds to wait for `initialize`.")
    prompt_timeout: float = Field(default=300.0, gt=0, description="Seconds to wait for one prompt turn.")


class LLMSettings(_Section):
    """Which backend produces generated world content."""

    provider: Literal["offline", "openai", "acp"] = Field(
        default="offline",
        description="`offline` uses the built-in sample world, `openai` calls the OpenAI API, "
        "`acp` drives an Agent Client Protocol agent such as Claude.",
    )
    model: str = "gpt-4.1-nano-2025-04-14"
    temperature: float = Field(default=1.0, ge=0.0, le=2.0)
    api_key_env: str = Field(default="OPENAI_API_KEY", description="Environment variable holding the OpenAI key.")
    api_key: Optional[SecretStr] = Field(default=None, description="Inline key. Prefer `api_key_env`.")
    base_url: Optional[str] = Field(default=None, description="OpenAI-compatible endpoint override.")
    acp: ACPSettings = Field(default_factory=ACPSettings)


class GameSettings(_Section):
    """World source and gameplay parameters."""

    world_file: str = Field(default="world_model.json", description="Where a generated world is read from / saved to.")
    world_source: Literal["auto", "file", "generate", "offline"] = Field(
        default="auto",
        description="`auto`: use world_file if present, else generate when the LLM provider is not "
        "`offline`, else the built-in sample world. `file`/`generate`/`offline` force one source.",
    )
    seed: Optional[int] = Field(default=None, description="RNG seed; random when unset.")
    map_width: int = Field(default=60, ge=10, le=200)
    map_height: int = Field(default=30, ge=10, le=100)
    item_count: int = Field(default=20, ge=0, le=500)
    wall_density: float = Field(default=0.04, ge=0.0, le=0.3)
    message_log_size: int = Field(default=8, ge=1, le=100)


class ServerSettings(_Section):
    """HTTP server for the web client."""

    host: str = Field(
        default="127.0.0.1",
        description="Bind address. Special values: `tailscale` (the host's Tailscale IPv4), "
        "`all` (0.0.0.0).",
    )
    port: int = Field(default=8765, ge=0, le=65535)
    auth_token: Optional[SecretStr] = Field(
        default=None, description="If set, API calls need `Authorization: Bearer <token>` or `?token=`."
    )
    max_sessions: int = Field(default=32, ge=1)
    session_ttl_seconds: float = Field(default=3600.0, gt=0, description="Idle sessions are dropped after this.")


class ClientSettings(_Section):
    """Local TCOD window."""

    tileset: str = "data/Alloy_curses_12x12.png"
    columns: int = 80
    rows: int = 50
    debug_events: bool = Field(default=False, description="Print every input event to stdout.")


class LoggingSettings(_Section):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


class AppConfig(_Section):
    """Root configuration object."""

    llm: LLMSettings = Field(default_factory=LLMSettings)
    game: GameSettings = Field(default_factory=GameSettings)
    server: ServerSettings = Field(default_factory=ServerSettings)
    client: ClientSettings = Field(default_factory=ClientSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)

    def redacted(self) -> dict[str, Any]:
        """Dump to plain data with every secret masked (safe to print/log)."""
        data = self.model_dump(mode="python")
        _mask_secrets(data, self)
        return data


def _mask_secrets(data: dict[str, Any], model: BaseModel) -> None:
    for name, value in list(data.items()):
        attr = getattr(model, name)
        if isinstance(attr, SecretStr):
            data[name] = "***" if attr.get_secret_value() else ""
        elif isinstance(attr, BaseModel) and isinstance(value, dict):
            _mask_secrets(value, attr)
