"""Standalone Transactional Outbox Worker (Part 3).

Processes pending `workflow_outbox` rows reliably without Redis or Kafka.
Usage:
    python scripts/run_outbox_worker.py --once
    python scripts/run_outbox_worker.py --poll-seconds 5
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.grievance_workflow import run_grievance_workflow  # noqa: E402
from app.models.governance import WorkflowOutbox  # noqa: E402


def process_pending_outbox(
    session: Session,
    *,
    limit: int = 20,
    embedding_provider: Any = None,
) -> dict[str, int]:
    """Process up to `limit` pending outbox events idempotently."""
    stmt = (
        select(WorkflowOutbox)
        .where(
            WorkflowOutbox.status.in_(["PENDING", "FAILED"]),
            WorkflowOutbox.attempts < WorkflowOutbox.max_attempts,
        )
        .order_by(WorkflowOutbox.created_at.asc())
        .limit(limit)
    )
    events = list(session.scalars(stmt).all())
    succeeded = 0
    failed = 0

    for event in events:
        event.status = "PROCESSING"
        event.attempts = (event.attempts or 0) + 1
        session.flush()
        try:
            payload = dict(event.payload or {})
            if event.event_type == "RUN_WORKFLOW":
                run_grievance_workflow(
                    session,
                    grievance_id=event.grievance_id,
                    classification_confidence=payload.get("classification_confidence", 0.85),
                    missing_mandatory_fields=payload.get("missing_mandatory_fields"),
                    embedding_provider=embedding_provider,
                )
            else:
                raise ValueError(f"Unsupported outbox event_type: {event.event_type!r}")
            event.status = "SUCCEEDED"
            event.last_error = None
            session.commit()
            succeeded += 1
        except Exception as exc:
            session.rollback()
            refreshed = session.get(WorkflowOutbox, event.id)
            if refreshed is not None:
                refreshed.status = "FAILED"
                refreshed.last_error = str(exc)[:1000]
                session.commit()
            failed += 1

    return {"scanned": len(events), "succeeded": succeeded, "failed": failed}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run GrievAI transactional outbox worker.")
    parser.add_argument("--once", action="store_true", help="Process one batch and exit.")
    parser.add_argument("--poll-seconds", type=float, default=5.0)
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    from app.database.connection import SessionLocal

    while True:
        with SessionLocal() as session:
            summary = process_pending_outbox(session, limit=args.limit)
        print(json.dumps(summary))
        if args.once:
            return 0
        time.sleep(max(1.0, args.poll_seconds))


if __name__ == "__main__":
    raise SystemExit(main())
