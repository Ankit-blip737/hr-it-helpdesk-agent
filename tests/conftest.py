"""Shared fixtures.

Tests run without an API key (LLM_PROVIDER=offline) and without a database
unless one is reachable; the Postgres tests skip themselves when it is not.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("LLM_PROVIDER", "offline")
os.environ.setdefault("AUTO_INGEST", "false")


def postgres_available() -> bool:
    try:
        import psycopg

        from app.config import get_settings

        with psycopg.connect(get_settings().database_url, connect_timeout=2) as connection:
            with connection.cursor() as cursor:
                cursor.execute("select 1 from employees limit 1")
                cursor.fetchone()
        return True
    except Exception:  # noqa: BLE001
        return False


requires_db = pytest.mark.skipif(not postgres_available(), reason="Postgres with seed data is not reachable")


@pytest.fixture(scope="session")
def db_required():
    if not postgres_available():
        pytest.skip("Postgres with seed data is not reachable; skipping database tests")


@pytest.fixture(scope="session")
def settings():
    from app.config import get_settings

    return get_settings()


@pytest.fixture(scope="session")
def store(settings):
    from app.rag.store import PolicyStore

    policy_store = PolicyStore(settings)
    if policy_store.count() == 0:
        policy_store.ingest(reset=True)
    return policy_store


@pytest.fixture(scope="session")
def audit(tmp_path_factory):
    from app.guardrails.audit import GuardrailAudit

    return GuardrailAudit(str(tmp_path_factory.mktemp("logs") / "audit.jsonl"))


@pytest.fixture(scope="session")
def agent(settings, store, audit):
    from app.agent.graph import HelpdeskAgent

    return HelpdeskAgent(settings=settings, store=store, audit=audit)
