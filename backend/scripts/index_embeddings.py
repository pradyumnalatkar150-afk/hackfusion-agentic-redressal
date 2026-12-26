"""Resumable, idempotent indexing script for historical grievance embeddings."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.connection import SessionLocal  # noqa: E402
from app.services.rag_service import index_historical_grievances  # noqa: E402


def main() -> int:
    with SessionLocal() as session:
        report = index_historical_grievances(session)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
