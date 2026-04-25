"""Per-user conversation state machine."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Optional


class SessionState(Enum):
    """Possible states a user can be in."""

    IDLE = auto()
    WAITING_TRIM_START = auto()
    WAITING_TRIM_END = auto()
    WAITING_TRIM_DURATION = auto()
    WAITING_RENAME = auto()
    WAITING_MERGE_FILES = auto()
    WAITING_MANUAL_SS_TIME = auto()


@dataclass
class SessionData:
    """Mutable data bag attached to a single user session."""

    state: SessionState = SessionState.IDLE
    media_message_id: Optional[int] = None
    media_file_id: Optional[str] = None
    media_file_name: Optional[str] = None
    media_duration: Optional[float] = None
    trim_mode: Optional[int] = None
    trim_start: Optional[str] = None
    trim_end: Optional[str] = None
    trim_duration: Optional[str] = None
    status_message_id: Optional[int] = None
    chat_id: Optional[int] = None
    extra: dict[str, Any] = field(default_factory=dict)


class UserSession:
    """Thread-safe, in-memory session store keyed by Telegram user-ID.

    Can be swapped for a Redis-backed implementation later by overriding
    the four public methods below.
    """

    def __init__(self) -> None:
        self._sessions: dict[int, SessionData] = {}
        self._lock = asyncio.Lock()

    # -- read ---------------------------------------------------------------

    async def get(self, user_id: int) -> SessionData:
        async with self._lock:
            if user_id not in self._sessions:
                self._sessions[user_id] = SessionData()
            return self._sessions[user_id]

    # -- write --------------------------------------------------------------

    async def set_state(
        self,
        user_id: int,
        state: SessionState,
        **kwargs: Any,
    ) -> SessionData:
        async with self._lock:
            session = self._sessions.setdefault(user_id, SessionData())
            session.state = state
            for key, value in kwargs.items():
                if hasattr(session, key):
                    setattr(session, key, value)
            return session

    async def update(self, user_id: int, **kwargs: Any) -> SessionData:
        async with self._lock:
            session = self._sessions.setdefault(user_id, SessionData())
            for key, value in kwargs.items():
                if hasattr(session, key):
                    setattr(session, key, value)
            return session

    # -- delete -------------------------------------------------------------

    async def clear(self, user_id: int) -> None:
        async with self._lock:
            self._sessions.pop(user_id, None)
