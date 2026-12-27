#!/usr/bin/env python3
"""AiRogue command line: ``python cli.py <command>``.

Commands: ``play`` (local window), ``serve`` (web server), ``generate`` (create a world file),
``config`` (show/paths/init), ``acp-check`` (verify the configured ACP agent).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

import yaml

from config import EXAMPLE_CONFIG, ConfigError, config_search_paths, load_config


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", help="path to a config file (also $AIROGUE_CONFIG)")
    parser.add_argument("--set", dest="overrides", action="append", default=[], metavar="KEY=VALUE",
                        help="override one setting, e.g. --set llm.provider=acp (repeatable)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="airogue", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_ in (("play", "open the local TCOD window"), ("serve", "run the web server"),
                        ("acp-check", "start the ACP agent and run a test prompt")):
        _common(sub.add_parser(name, help=help_))
    gen = sub.add_parser("generate", help="generate a world with the configured LLM and save it")
    _common(gen)
    gen.add_argument("--output", help="output file (default: game.world_file)")
    cfg = sub.add_parser("config", help="inspect configuration")
    _common(cfg)
    cfg.add_argument("action", choices=["show", "paths", "init"])
    cfg.add_argument("--path", help="for init: where to write (default: ./airogue.yaml)")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = load_config(args.config, args.overrides)
        return _dispatch(args, config)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def _dispatch(args: argparse.Namespace, config) -> int:  # noqa: ANN001
    if args.command == "config":
        if args.action == "show":
            print(yaml.safe_dump(config.redacted(), sort_keys=False), end="")
        elif args.action == "paths":
            for path in config_search_paths(args.config):
                print(f"{'*' if path.is_file() else ' '} {path}")
        else:
            target = Path(args.path or "airogue.yaml")
            if target.exists():
                print(f"error: {target} already exists", file=sys.stderr)
                return 1
            target.write_text(EXAMPLE_CONFIG, encoding="utf-8")
            print(f"wrote {target}")
        return 0
    if args.command == "play":
        import main as play

        play.main(config)
        return 0
    if args.command == "serve":
        from server.__main__ import main as serve

        return serve([*(["--config", args.config] if args.config else []), *sum((["--set", o] for o in args.overrides), [])])
    if args.command == "generate":
        from game.world_source import WorldSourceError, generate_world_model, save_world_file

        try:
            model = generate_world_model(config)
        except WorldSourceError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        out = Path(args.output or config.game.world_file)
        save_world_file(model, out)
        print(f"{model.title}: saved to {out}")
        return 0
    if args.command == "acp-check":
        return _acp_check(config)
    return 1


def _acp_check(config) -> int:  # noqa: ANN001
    from llm.backends.acp_client import ACPClient, ACPError

    s = config.llm.acp
    client = ACPClient(s.command, s.env, s.path_prepend, s.cwd, s.permission_policy, s.startup_timeout, s.prompt_timeout)
    try:
        client.start()
        session = client.new_session()
        result = client.prompt(session["sessionId"], "Reply with exactly the word: pong")
        print(json.dumps({"agent": client.agent_info, "stop_reason": result.stop_reason, "reply": result.text.strip()}, indent=2))
        return 0
    except ACPError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
