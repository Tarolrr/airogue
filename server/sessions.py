"""Server-side game sessions."""
from __future__ import annotations

import secrets
import threading
import time
from random import Random
from typing import Callable, Optional

from game.engine import GameSession
from game.protocol import Command, Snapshot


class SessionLimitError(RuntimeError):
    pass


class Session:
    """One player's game plus change notification for streaming clients."""

    def __init__(self, session_id: str, game: GameSession) -> None:
        self.id = session_id
        self.game = game
        self.cond = threading.Condition()
        self.touched = time.monotonic()

    def snapshot(self) -> Snapshot:
        with self.cond:
            return self.game.snapshot()

    def apply(self, command: Command) -> Snapshot:
        with self.cond:
            self.game.apply(command)
            self.touched = time.monotonic()
            self.cond.notify_all()
            return self.game.snapshot()

    def wait_for_change(self, since: int, timeout: float) -> Optional[Snapshot]:
        """Block until the state version exceeds ``since``; ``None`` on timeout."""
        with self.cond:
            self.cond.wait_for(lambda: self.game.version > since, timeout)
            return self.game.snapshot() if self.game.version > since else None


class SessionStore:
    def __init__(self, factory: Callable[[Random], GameSession], max_sessions: int, ttl: float) -> None:
        self._factory = factory
        self._max = max_sessions
        self._ttl = ttl
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()

    def create(self, seed: Optional[int] = None) -> Session:
        with self._lock:
            self._expire_locked()
            if len(self._sessions) >= self._max:
                raise SessionLimitError(f"session limit of {self._max} reached")
            session = Session(secrets.token_urlsafe(9), self._factory(Random(seed)))
            self._sessions[session.id] = session
            return session

    def get(self, session_id: str) -> Optional[Session]:
        with self._lock:
            self._expire_locked()
            session = self._sessions.get(session_id)
            if session is not None:
                session.touched = time.monotonic()
            return session

    def _expire_locked(self) -> None:
        now = time.monotonic()
        for sid in [s for s, v in self._sessions.items() if now - v.touched > self._ttl]:
            del self._sessions[sid]

    def __len__(self) -> int:
        return len(self._sessions)
