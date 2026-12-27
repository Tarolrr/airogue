"""HTTP server: JSON API + Server-Sent Events + static web client (stdlib only).

Routes
------
``GET  /``                              web client
``GET  /static/<file>``                 web client assets
``GET  /api/health``                    liveness + world title
``POST /api/sessions``                  ``{"seed": int?}`` -> ``{"id", "snapshot"}``
``GET  /api/sessions/<id>``             current snapshot
``POST /api/sessions/<id>/commands``    one command (``game.protocol``) -> snapshot
``GET  /api/sessions/<id>/events``      SSE stream of snapshots (``?since=<version>``)

With ``server.auth_token`` set, ``/api/*`` requires ``Authorization: Bearer`` or ``?token=``.
"""
from __future__ import annotations

import hmac
import json
import logging
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from random import Random
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

from pydantic import TypeAdapter, ValidationError

from config import AppConfig
from game.engine import GameSession
from game.protocol import Command
from game.world_tools import new_world
from llm.models import WorldModel
from server.netutil import resolve_host
from server.sessions import SessionLimitError, SessionStore

logger = logging.getLogger(__name__)

WEB_ROOT = Path(__file__).resolve().parent.parent / "web"
MAX_BODY = 4096
SSE_KEEPALIVE = 15.0
_COMMAND = TypeAdapter(Command)


class GameHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def __init__(self, address: tuple[str, int], config: AppConfig, world_model: WorldModel) -> None:
        self.config = config
        self.world_model = world_model
        self.token: Optional[str] = (
            config.server.auth_token.get_secret_value() if config.server.auth_token else None
        ) or None
        self.sessions = SessionStore(self._new_game, config.server.max_sessions, config.server.session_ttl_seconds)
        super().__init__(address, Handler)

    def handle_error(self, request: Any, client_address: Any) -> None:
        import sys

        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionError, TimeoutError)):  # client went away: not an error
            logger.debug("connection from %s dropped: %s", client_address, exc)
            return
        logger.exception("error handling request from %s", client_address)

    def _new_game(self, rng: Random) -> GameSession:
        return GameSession(new_world(self.world_model, self.config.game, rng))


def create_server(config: AppConfig, world_model: WorldModel) -> GameHTTPServer:
    """Bind a server for ``config.server`` (``tailscale``/``all`` hosts are resolved here)."""
    host = resolve_host(config.server.host)
    return GameHTTPServer((host, config.server.port), config, world_model)


class Handler(BaseHTTPRequestHandler):
    server: GameHTTPServer
    server_version = "AiRogue"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        logger.debug("%s - %s", self.address_string(), fmt % args)

    # -- helpers ------------------------------------------------------------
    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = payload.model_dump_json() if hasattr(payload, "model_dump_json") else json.dumps(payload)
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _error(self, status: HTTPStatus, message: str) -> None:
        self._send_json({"error": message}, status)

    def _authorized(self, query: dict[str, list[str]]) -> bool:
        token = self.server.token
        if token is None:
            return True
        header = self.headers.get("Authorization", "")
        supplied = header[7:] if header.startswith("Bearer ") else (query.get("token") or [""])[0]
        return hmac.compare_digest(supplied.encode(), token.encode())

    def _read_json(self) -> Any:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            raise ValueError("request body too large")
        raw = self.rfile.read(length) if length else b""
        return json.loads(raw) if raw else {}

    # -- routing ------------------------------------------------------------
    def do_GET(self) -> None:
        url = urlparse(self.path)
        query = parse_qs(url.query)
        parts = [p for p in url.path.split("/") if p]
        if url.path == "/" or url.path == "/index.html":
            return self._static("index.html")
        if parts[:1] == ["static"] and len(parts) == 2:
            return self._static(parts[1])
        if parts[:1] != ["api"]:
            return self._error(HTTPStatus.NOT_FOUND, "not found")
        if not self._authorized(query):
            return self._error(HTTPStatus.UNAUTHORIZED, "missing or invalid token")
        if parts == ["api", "health"]:
            return self._send_json({"status": "ok", "title": self.server.world_model.title, "sessions": len(self.server.sessions)})
        if len(parts) == 3 and parts[1] == "sessions":
            session = self.server.sessions.get(parts[2])
            if session is None:
                return self._error(HTTPStatus.NOT_FOUND, "unknown session")
            return self._send_json(session.snapshot())
        if len(parts) == 4 and parts[1] == "sessions" and parts[3] == "events":
            session = self.server.sessions.get(parts[2])
            if session is None:
                return self._error(HTTPStatus.NOT_FOUND, "unknown session")
            return self._events(session, query)
        self._error(HTTPStatus.NOT_FOUND, "not found")

    def do_HEAD(self) -> None:
        # Liveness probes: report the status GET would give for static pages, without a body.
        path = urlparse(self.path).path
        ok = path in ("/", "/index.html") or (path.startswith("/static/") and (WEB_ROOT / path[8:]).is_file())
        self.send_response(200 if ok else 404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self) -> None:
        url = urlparse(self.path)
        query = parse_qs(url.query)
        parts = [p for p in url.path.split("/") if p]
        if parts[:1] != ["api"]:
            return self._error(HTTPStatus.NOT_FOUND, "not found")
        if not self._authorized(query):
            return self._error(HTTPStatus.UNAUTHORIZED, "missing or invalid token")
        try:
            body = self._read_json()
        except (ValueError, json.JSONDecodeError) as exc:
            self.close_connection = True  # an unread body would corrupt the next request
            return self._error(HTTPStatus.BAD_REQUEST, f"invalid JSON body: {exc}")
        if parts == ["api", "sessions"]:
            seed = body.get("seed") if isinstance(body, dict) else None
            if seed is not None and not isinstance(seed, int):
                return self._error(HTTPStatus.BAD_REQUEST, "seed must be an integer")
            try:
                session = self.server.sessions.create(seed)
            except SessionLimitError as exc:
                return self._error(HTTPStatus.SERVICE_UNAVAILABLE, str(exc))
            return self._send_json({"id": session.id, "snapshot": session.snapshot().model_dump()}, HTTPStatus.CREATED)
        if len(parts) == 4 and parts[1] == "sessions" and parts[3] == "commands":
            session = self.server.sessions.get(parts[2])
            if session is None:
                return self._error(HTTPStatus.NOT_FOUND, "unknown session")
            try:
                command = _COMMAND.validate_python(body)
            except ValidationError as exc:
                return self._error(HTTPStatus.BAD_REQUEST, f"invalid command: {exc.errors()[0]['msg']}")
            return self._send_json(session.apply(command))
        self._error(HTTPStatus.NOT_FOUND, "not found")

    # -- SSE ----------------------------------------------------------------
    def _events(self, session: Any, query: dict[str, list[str]]) -> None:
        try:
            since = int((query.get("since") or ["-1"])[0])
        except ValueError:
            return self._error(HTTPStatus.BAD_REQUEST, "since must be an integer")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            while True:
                snap = session.wait_for_change(since, SSE_KEEPALIVE)
                if snap is None:
                    self.wfile.write(b": keepalive\n\n")
                else:
                    since = snap.version
                    self.wfile.write(f"id: {snap.version}\ndata: {snap.model_dump_json()}\n\n".encode())
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    # -- static -------------------------------------------------------------
    def _static(self, name: str) -> None:
        path = (WEB_ROOT / name).resolve()
        if WEB_ROOT not in path.parents or not path.is_file():
            return self._error(HTTPStatus.NOT_FOUND, "not found")
        data = path.read_bytes()
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8" if ctype.startswith("text/") or ctype.endswith("javascript") else ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)
