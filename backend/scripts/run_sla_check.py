"""Idempotent scheduled job script to evaluate active SLAs and create proactive alerts."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database.connection import SessionLocal  # noqa: E402
from app.services.sla_service import evaluate_all_active_slas  # noqa: E402


def main() -> int:
    with SessionLocal() as session:
        result = evaluate_all_active_slas(session)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
