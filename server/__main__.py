"""``python -m server`` — serve the web client."""
from __future__ import annotations

import argparse
import logging
import sys
from typing import Optional, Sequence

from config import ConfigError, load_config
from game.world_source import WorldSourceError, resolve_world_model
from server.app import create_server
from server.netutil import HostResolutionError


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="AiRogue web server")
    parser.add_argument("--config", help="path to a config file")
    parser.add_argument("--set", dest="overrides", action="append", default=[], metavar="KEY=VALUE")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config, args.overrides)
        logging.basicConfig(level=config.logging.level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        world_model = resolve_world_model(config)
        server = create_server(config, world_model)
    except (ConfigError, WorldSourceError, HostResolutionError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    host, port = server.server_address[:2]
    print(f"AiRogue '{world_model.title}' serving on http://{host}:{port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
