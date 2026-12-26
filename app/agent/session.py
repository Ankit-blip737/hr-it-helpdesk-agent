"""In-memory conversation history.

Enough for a demo and a single process. A production deployment would key this
by authenticated user and store it in Redis or Postgres; the agent only needs
the last few turns to resolve follow-up questions.
"""

from __future__ import annotations

import threading
from collections import defaultdict, deque

MAX_TURNS = 6


class SessionStore:
    def __init__(self, max_turns: int = MAX_TURNS) -> None:
        self._turns: dict[str, deque] = defaultdict(lambda: deque(maxlen=max_turns * 2))
        self._lock = threading.Lock()

    def history(self, session_id: str) -> list[dict]:
        with self._lock:
            return list(self._turns[session_id])

    def add(self, session_id: str, question: str, answer: str) -> None:
        with self._lock:
            self._turns[session_id].append({"role": "employee", "content": question})
            self._turns[session_id].append({"role": "assistant", "content": answer})

    def clear(self, session_id: str) -> None:
        with self._lock:
            self._turns.pop(session_id, None)
