"""Guardrail audit trail.

Every block, redaction and citation problem is recorded with a timestamp so
the demo (and an interviewer) can see the guardrails doing something rather
than taking our word for it. Kept in memory for the API and appended to a JSONL
file for later inspection.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections import deque
from datetime import datetime, timezone

log = logging.getLogger(__name__)


class GuardrailAudit:
    def __init__(self, path: str = "logs/guardrail_audit.jsonl", max_memory: int = 300) -> None:
        self._path = path
        self._events: deque[dict] = deque(maxlen=max_memory)
        self._lock = threading.Lock()

    def record(self, event: str, **fields) -> dict:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "event": event,
            **fields,
        }
        with self._lock:
            self._events.append(entry)
            try:
                directory = os.path.dirname(self._path)
                if directory:
                    os.makedirs(directory, exist_ok=True)
                with open(self._path, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
            except OSError as exc:  # logging must never break the request
                log.debug("could not write audit log: %s", exc)
        return entry

    def recent(self, limit: int = 20) -> list[dict]:
        with self._lock:
            return list(self._events)[-limit:][::-1]

    def counts(self) -> dict[str, int]:
        with self._lock:
            counts: dict[str, int] = {}
            for entry in self._events:
                counts[entry["event"]] = counts.get(entry["event"], 0) + 1
            return counts
