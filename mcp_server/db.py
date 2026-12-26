"""Postgres connection helper for the MCP tools.

One short-lived connection per tool call keeps the server stateless and makes
it safe to run as a stdio subprocess of the agent.
"""

from __future__ import annotations

import logging
import os
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

log = logging.getLogger(__name__)


def database_url() -> str:
    return os.getenv("DATABASE_URL", "postgresql://helpdesk:helpdesk@localhost:5432/helpdesk")


@contextmanager
def connect():
    with psycopg.connect(database_url(), row_factory=dict_row, connect_timeout=5) as connection:
        yield connection
