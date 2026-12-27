"""Minimal Agent Client Protocol (ACP) client over stdio.

ACP is JSON-RPC 2.0, one JSON message per line, between a *client* (this
module) and an *agent* subprocess (for example ``claude-agent-acp``).  This
client implements what text generation needs:

* ``initialize`` handshake with protocol-version check
* ``authenticate`` when the agent reports it is required
* ``session/new``, ``session/prompt`` (with streamed ``session/update``
  notifications), ``session/cancel`` and ``session/set_config_option``
* answering agent->client requests: ``session/request_permission`` follows the
  configured policy; file-system and terminal capabilities are *not*
  advertised and are refused with "method not found"

No third-party dependency is used on purpose: the project pins an old
pydantic/langchain stack.
"""
from __future__ import annotations

import itertools
import json
import logging
import os
import queue
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator, Optional

logger = logging.getLogger(__name__)

PROTOCOL_VERSION = 1
CLIENT_INFO = {"name": "airogue", "title": "AiRogue", "version": "0.1.0"}


class ACPError(RuntimeError):
    """Protocol, process or timeout failure."""


class ACPRPCError(ACPError):
    """The agent answered a request with a JSON-RPC error."""

    def __init__(self, code: int, message: str, data: Any = None) -> None:
        super().__init__(f"ACP error {code}: {message}" + (f" ({data})" if data else ""))
        self.code = code
        self.message = message
        self.data = data


@dataclass
class PromptResult:
    """Outcome of one prompt turn."""

    text: str
    stop_reason: str
    thoughts: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    permission_requests: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _Pending:
    event: threading.Event = field(default_factory=threading.Event)
    result: Any = None
    error: Optional[ACPRPCError] = None


@dataclass
class _Turn:
    """Accumulates streamed updates of one in-flight prompt."""

    chunks: "queue.Queue[Optional[str]]" = field(default_factory=queue.Queue)
    text: list[str] = field(default_factory=list)
    thoughts: list[str] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    permissions: list[dict[str, Any]] = field(default_factory=list)
    on_update: Optional[Callable[[dict[str, Any]], None]] = None
    stop_reason: str = "end_turn"
    timed_out: bool = False


class ACPClient:
    """Spawns an ACP agent and speaks the protocol with it.

    Thread-safe for concurrent ``prompt`` calls on *different* sessions.
    """

    def __init__(
        self,
        command: list[str],
        env: Optional[dict[str, str]] = None,
        path_prepend: Optional[list[str]] = None,
        cwd: Optional[str] = None,
        permission_policy: str = "reject",
        startup_timeout: float = 60.0,
        prompt_timeout: float = 300.0,
    ) -> None:
        if not command:
            raise ACPError("ACP command is empty")
        if permission_policy not in ("reject", "allow"):
            raise ACPError(f"unknown permission policy {permission_policy!r}")
        self.command = list(command)
        self.extra_env = dict(env or {})
        self.path_prepend = list(path_prepend or [])
        self.cwd = cwd
        self.permission_policy = permission_policy
        self.startup_timeout = startup_timeout
        self.prompt_timeout = prompt_timeout

        self.agent_info: dict[str, Any] = {}
        self.agent_capabilities: dict[str, Any] = {}
        self.auth_methods: list[dict[str, Any]] = []

        self._proc: Optional[subprocess.Popen[str]] = None
        self._ids = itertools.count(1)
        self._pending: dict[int, _Pending] = {}
        self._turns: dict[str, _Turn] = {}
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._tmpdir: Optional[tempfile.TemporaryDirectory[str]] = None
        self._stderr_tail: list[str] = []
        self._closed = False

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> "ACPClient":
        """Spawn the agent and complete the ``initialize`` handshake."""
        if self._proc is not None:
            return self
        env = dict(os.environ)
        env.update(self.extra_env)
        if self.path_prepend:
            env["PATH"] = os.pathsep.join([*self.path_prepend, env.get("PATH", "")])
        try:
            self._proc = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                env=env,
            )
        except OSError as exc:
            raise ACPError(f"cannot start ACP agent {self.command!r}: {exc}") from exc
        threading.Thread(target=self._read_loop, name="acp-stdout", daemon=True).start()
        threading.Thread(target=self._stderr_loop, name="acp-stderr", daemon=True).start()
        try:
            result = self._request(
                "initialize",
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "clientCapabilities": {},  # no fs, no terminal
                    "clientInfo": CLIENT_INFO,
                },
                timeout=self.startup_timeout,
            )
        except ACPError:
            self.close()
            raise
        version = result.get("protocolVersion")
        if version != PROTOCOL_VERSION:
            self.close()
            raise ACPError(f"agent speaks ACP v{version}, client supports v{PROTOCOL_VERSION}")
        self.agent_info = result.get("agentInfo") or {}
        self.agent_capabilities = result.get("agentCapabilities") or {}
        self.auth_methods = result.get("authMethods") or []
        return self

    def close(self) -> None:
        """Terminate the agent process (idempotent)."""
        self._closed = True
        proc, self._proc = self._proc, None
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except OSError:
                pass
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        self._fail_all(ACPError("ACP client closed"))
        if self._tmpdir is not None:
            self._tmpdir.cleanup()
            self._tmpdir = None

    def __enter__(self) -> "ACPClient":
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ------------------------------------------------------------------ API
    def authenticate(self, method_id: str) -> None:
        self._request("authenticate", {"methodId": method_id}, timeout=self.startup_timeout)

    def new_session(self, cwd: Optional[str] = None, mcp_servers: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
        """Create a session; returns the agent result (``sessionId``, modes, config options...)."""
        if cwd is None:
            cwd = self.cwd or self._private_dir()
        return self._request(
            "session/new",
            {"cwd": os.path.abspath(cwd), "mcpServers": mcp_servers or []},
            timeout=self.startup_timeout,
        )

    def open_session(
        self, cwd: Optional[str] = None, mode: Optional[str] = None, model: Optional[str] = None
    ) -> str:
        """``new_session`` plus validated ``mode``/``model`` selection; returns the session id.

        Raises :class:`ACPError` if the agent lists its accepted values and the requested
        one is not among them, so a safety-relevant ``mode`` is never silently wrong.
        """
        session = self.new_session(cwd)
        session_id = session["sessionId"]
        for option, wanted in (("mode", mode), ("model", model)):
            if not wanted:
                continue
            accepted = self.config_option_values(session, option)
            if option == "mode" and not accepted:  # older agents list modes separately
                accepted = [m["id"] for m in (session.get("modes") or {}).get("availableModes", [])]
            if accepted and wanted not in accepted:
                raise ACPError(f"ACP {option} {wanted!r} not offered by the agent; available: {', '.join(accepted)}")
            if (session.get("modes") or {}).get("currentModeId") == wanted and option == "mode":
                continue
            self.set_config_option(session_id, option, wanted)
        return session_id

    def set_config_option(self, session_id: str, config_id: str, value: str) -> Any:
        return self._request(
            "session/set_config_option",
            {"sessionId": session_id, "configId": config_id, "value": value},
            timeout=self.startup_timeout,
        )

    def config_option_values(self, session: dict[str, Any], config_id: str) -> list[str]:
        """Values the agent accepts for a config option, from a ``session/new`` result."""
        for option in session.get("configOptions") or []:
            if option.get("id") == config_id:
                values: list[str] = []
                for item in option.get("options") or []:
                    if "value" in item:
                        values.append(item["value"])
                    for sub in item.get("options") or []:  # grouped options
                        values.append(sub["value"])
                return values
        return []

    def prompt(
        self,
        session_id: str,
        text: str,
        timeout: Optional[float] = None,
        on_update: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> PromptResult:
        """Send one user turn and wait for it to finish."""
        turn = _Turn(on_update=on_update)
        for _ in self._iter_prompt(session_id, text, timeout, turn):
            pass
        return PromptResult(
            text="".join(turn.text),
            stop_reason=turn.stop_reason,
            thoughts="".join(turn.thoughts),
            tool_calls=turn.tool_calls,
            permission_requests=turn.permissions,
        )

    def stream_prompt(self, session_id: str, text: str, timeout: Optional[float] = None) -> Iterator[str]:
        """Yield assistant text chunks as they arrive."""
        turn = _Turn()
        yield from self._iter_prompt(session_id, text, timeout, turn)

    def cancel(self, session_id: str) -> None:
        """Ask the agent to stop the running turn (notification; no response)."""
        self._notify("session/cancel", {"sessionId": session_id})

    # ------------------------------------------------------------------ internals
    def _private_dir(self) -> str:
        if self._tmpdir is None:
            self._tmpdir = tempfile.TemporaryDirectory(prefix="airogue-acp-")
        return self._tmpdir.name

    def _iter_prompt(self, session_id: str, text: str, timeout: Optional[float], turn: _Turn) -> Iterator[str]:
        deadline_timeout = self.prompt_timeout if timeout is None else timeout
        with self._lock:
            if session_id in self._turns:
                raise ACPError(f"session {session_id} already has a prompt in flight")
            self._turns[session_id] = turn
        req_id, pending = self._send_request(
            "session/prompt",
            {"sessionId": session_id, "prompt": [{"type": "text", "text": text}]},
        )
        deadline = time.monotonic() + deadline_timeout
        cancelled = False
        try:
            while True:
                try:
                    chunk = turn.chunks.get(timeout=0.1)
                except queue.Empty:
                    chunk = None
                if chunk:
                    yield chunk
                    continue
                if pending.event.is_set() and turn.chunks.empty():
                    break
                if time.monotonic() > deadline:
                    if cancelled:
                        raise ACPError(f"prompt timed out after {deadline_timeout}s and agent ignored cancel")
                    cancelled = True
                    turn.timed_out = True
                    self.cancel(session_id)
                    deadline = time.monotonic() + 10.0  # grace period for the cancelled response
        finally:
            with self._lock:
                self._turns.pop(session_id, None)
                self._pending.pop(req_id, None)
        if pending.error is not None:
            raise pending.error
        if turn.timed_out:
            raise ACPError(f"prompt timed out after {deadline_timeout}s (cancelled)")
        turn.stop_reason = (pending.result or {}).get("stopReason", "end_turn")

    def _send_request(self, method: str, params: dict[str, Any]) -> tuple[int, _Pending]:
        req_id = next(self._ids)
        pending = _Pending()
        with self._lock:
            self._pending[req_id] = pending
        try:
            self._write({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        except ACPError:
            with self._lock:
                self._pending.pop(req_id, None)
            raise
        return req_id, pending

    def _request(self, method: str, params: dict[str, Any], timeout: float) -> Any:
        req_id, pending = self._send_request(method, params)
        if not pending.event.wait(timeout):
            with self._lock:
                self._pending.pop(req_id, None)
            raise ACPError(f"ACP request {method} timed out after {timeout}s{self._stderr_hint()}")
        with self._lock:
            self._pending.pop(req_id, None)
        if pending.error is not None:
            raise pending.error
        return pending.result or {}

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        self._write({"jsonrpc": "2.0", "method": method, "params": params})

    def _write(self, message: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.poll() is not None:
            raise ACPError(f"ACP agent is not running{self._stderr_hint()}")
        line = json.dumps(message, separators=(",", ":")) + "\n"
        with self._write_lock:
            try:
                proc.stdin.write(line)
                proc.stdin.flush()
            except (OSError, ValueError) as exc:
                raise ACPError(f"failed to write to ACP agent: {exc}") from exc

    def _stderr_hint(self) -> str:
        return f"; agent stderr: {' | '.join(self._stderr_tail[-3:])}" if self._stderr_tail else ""

    def _read_loop(self) -> None:
        proc = self._proc
        assert proc is not None and proc.stdout is not None
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                logger.debug("ignoring non-JSON agent output: %.200s", line)
                continue
            try:
                self._dispatch(message)
            except Exception:  # never let one bad message kill the reader
                logger.exception("error handling ACP message")
        if not self._closed:
            self._fail_all(ACPError(f"ACP agent exited{self._stderr_hint()}"))

    def _stderr_loop(self) -> None:
        proc = self._proc
        assert proc is not None and proc.stderr is not None
        for line in proc.stderr:
            line = line.rstrip()
            if line:
                self._stderr_tail = (self._stderr_tail + [line])[-20:]
                logger.debug("acp agent: %s", line)

    def _fail_all(self, error: ACPError) -> None:
        with self._lock:
            pendings = list(self._pending.values())
            turns = list(self._turns.values())
        for pending in pendings:
            if not pending.event.is_set():
                pending.error = ACPRPCError(-32000, str(error))
                pending.event.set()
        for turn in turns:
            turn.chunks.put(None)

    def _dispatch(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        if method is None:  # response
            with self._lock:
                pending = self._pending.get(message.get("id"))  # type: ignore[arg-type]
            if pending is None:
                return
            if "error" in message:
                err = message["error"] or {}
                pending.error = ACPRPCError(err.get("code", -32000), err.get("message", "error"), err.get("data"))
            else:
                pending.result = message.get("result")
            pending.event.set()
        elif "id" in message:  # request from the agent
            self._handle_agent_request(message)
        else:  # notification
            if method == "session/update":
                self._handle_update(message.get("params") or {})

    def _handle_update(self, params: dict[str, Any]) -> None:
        update = params.get("update") or {}
        with self._lock:
            turn = self._turns.get(params.get("sessionId", ""))
        if turn is None:
            return
        kind = update.get("sessionUpdate")
        content = update.get("content") or {}
        if kind == "agent_message_chunk" and content.get("type") == "text":
            turn.text.append(content.get("text", ""))
            turn.chunks.put(content.get("text", ""))
        elif kind == "agent_thought_chunk" and content.get("type") == "text":
            turn.thoughts.append(content.get("text", ""))
        elif kind in ("tool_call", "tool_call_update"):
            turn.tool_calls.append(update)
        if turn.on_update is not None:
            try:
                turn.on_update(update)
            except Exception:
                logger.exception("on_update callback failed")

    def _handle_agent_request(self, message: dict[str, Any]) -> None:
        method = message["method"]
        params = message.get("params") or {}
        if method == "session/request_permission":
            options = params.get("options") or []
            outcome = self._permission_outcome(options)
            with self._lock:
                turn = self._turns.get(params.get("sessionId", ""))
            if turn is not None:
                turn.permissions.append({"toolCall": params.get("toolCall"), "outcome": outcome})
            self._reply(message["id"], result={"outcome": outcome})
        else:
            self._reply(message["id"], error={"code": -32601, "message": f"method not supported: {method}"})

    def _permission_outcome(self, options: list[dict[str, Any]]) -> dict[str, Any]:
        wanted = ("allow_once", "allow_always") if self.permission_policy == "allow" else ("reject_once", "reject_always")
        for kind in wanted:
            for option in options:
                if option.get("kind") == kind:
                    return {"outcome": "selected", "optionId": option["optionId"]}
        return {"outcome": "cancelled"}

    def _reply(self, request_id: Any, result: Any = None, error: Optional[dict[str, Any]] = None) -> None:
        message: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id}
        if error is not None:
            message["error"] = error
        else:
            message["result"] = result if result is not None else {}
        try:
            self._write(message)
        except ACPError:
            logger.debug("could not reply to agent request", exc_info=True)
