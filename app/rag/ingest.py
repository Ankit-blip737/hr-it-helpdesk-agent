"""Rebuild the vector index from data/policies.

    python -m app.rag.ingest
"""

from __future__ import annotations

import json
import logging

from app.config import get_settings
from app.rag.store import PolicyStore


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    store = PolicyStore(settings)
    print(json.dumps(store.ingest(reset=True), indent=2))


if __name__ == "__main__":
    main()
