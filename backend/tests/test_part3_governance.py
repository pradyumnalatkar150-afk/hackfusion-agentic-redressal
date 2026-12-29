"""Automated tests for Part 3: Auth/RBAC, Citizen Dispute & Auto-Reopen, Outbox Worker, and Live Tracing."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.v1.grievances import (  # noqa: E402
    CitizenFeedbackActionRequest,
    confirm_resolution,
    dispute_resolution,
)
from app.core.security import (  # noqa: E402
    create_access_token,
    decode_access_token,
    hash_password,
    require_roles,
    verify_password,
)
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Base,
    CitizenDispute,
    Department,
    GrievanceCategory,
    OperationalAuditLog,
    OperationalGrievance,
    OperationalHumanReview,
    WorkflowOutbox,
)
from app.services.observability import get_local_traces  # noqa: E402
from scripts.run_outbox_worker import process_pending_outbox  # noqa: E402


class _FakeEmbeddingProvider:
    model = "fake-p3-v1"
    dimensions = 4

    def embed(self, text: str) -> list[float]:
        return [0.25, 0.25, 0.25, 0.25]


class TestPart3Governance(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionFactory = sessionmaker(bind=self.engine, class_=Session)
        with self.SessionFactory() as db:
            db.add(
                Department(
                    department_id="D001",
                    department_name="Public Works Department",
                    service_scope="Roads",
                    jurisdiction_type="District-wide",
                    jurisdiction_mapping="Nanded",
                    contact_email_demo="demo-pwd@example.invalid",
                    contact_channel="Mock",
                    mock_webhook_id="MOCK-D001",
                    is_real_contact=False,
                )
            )
            db.add(
                GrievanceCategory(
                    category_id="C001",
                    category="Roads",
                    subcategory="Potholes",
                    department_id="D001",
                    default_assignee="PWD Duty Officer (Demo)",
                    default_priority="HIGH",
                    sla_days=5,
                    sensitive=False,
                    identity_hiding=False,
                    ai_auto_close_allowed=True,
                    human_review_required=False,
                )
            )
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()

    def _add_grievance(self, db: Session, ref: str, status: str = "RESOLVED") -> OperationalGrievance:
        g = OperationalGrievance(
            reference_number=ref,
            complaint_text="Pothole near station road. Contact 9876543210.",
            category_id="C001",
            department_id="D001",
            broad_location_taluka="Nanded",
            broad_location_locality="Station Road",
            status=status,
            priority="HIGH",
            sla_days=5,
            sensitive=False,
            identity_hiding=False,
            human_review_required=False,
            ai_auto_close_allowed=True,
            submitted_at=datetime.now(timezone.utc),
        )
        db.add(g)
        db.commit()
        db.refresh(g)
        return g

    def test_routes_registered(self) -> None:
        paths = set(app.openapi()["paths"].keys())
        self.assertIn("/api/v1/auth/register", paths)
        self.assertIn("/api/v1/auth/login", paths)
        self.assertIn("/api/v1/auth/me", paths)
        self.assertIn("/api/v1/grievances/{grievance_id}/confirm-resolution", paths)
        self.assertIn("/api/v1/grievances/{grievance_id}/dispute", paths)
        self.assertIn("/api/v1/grievances/{grievance_id}/disputes", paths)

    def test_password_hash_and_token_tamper_detection(self) -> None:
        hashed = hash_password("StrongPass123!")
        self.assertNotEqual(hashed, "StrongPass123!")
        self.assertTrue(verify_password("StrongPass123!", hashed))
        self.assertFalse(verify_password("WrongPass", hashed))

        token = create_access_token(subject="user-1", role="officer", department_id="D001")
        claims = decode_access_token(token)
        self.assertEqual(claims["sub"], "user-1")
        self.assertEqual(claims["role"], "officer")

        with self.assertRaises(ValueError):
            decode_access_token(token + "tampered")

    def test_rbac_role_checker(self) -> None:
        checker = require_roles("officer", "supervisor")
        allowed = checker({"sub": "u1", "role": "officer"})
        self.assertEqual(allowed["role"], "officer")
        with self.assertRaises(HTTPException) as ctx:
            checker({"sub": "u2", "role": "citizen"})
        self.assertEqual(ctx.exception.status_code, 403)

    def test_citizen_confirm_resolution_closes_grievance(self) -> None:
        with self.SessionFactory() as db:
            g = self._add_grievance(db, "HF-P3-1", status="RESOLVED")
            res = confirm_resolution(
                g.id,
                CitizenFeedbackActionRequest(reason="Road fixed well.", actor_id="citizen-1"),
                db=db,
            )
            self.assertEqual(res.outcome, "CONFIRMED_CLOSED")
            self.assertEqual(db.get(OperationalGrievance, g.id).status, "CLOSED")
            self.assertEqual(db.scalar(select(func.count()).select_from(CitizenDispute)), 1)

    def test_citizen_dispute_auto_reopens_and_queues_supervisor_review(self) -> None:
        with self.SessionFactory() as db:
            g = self._add_grievance(db, "HF-P3-2", status="RESOLVED")
            res = dispute_resolution(
                g.id,
                CitizenFeedbackActionRequest(reason="Pothole still open.", actor_id="citizen-2"),
                db=db,
            )
            self.assertEqual(res.outcome, "DISPUTED_REOPENED")
            self.assertEqual(db.get(OperationalGrievance, g.id).status, "IN_PROGRESS")
            review = db.scalar(select(OperationalHumanReview))
            self.assertIsNotNone(review)
            self.assertEqual(review.reviewer_role, "SUPERVISOR")
            audit = db.scalar(select(OperationalAuditLog))
            self.assertIsNotNone(audit)
            self.assertEqual(audit.action, "CITIZEN_DISPUTED_REOPENED")

    def test_outbox_worker_runs_workflow_and_emits_sanitized_trace(self) -> None:
        with self.SessionFactory() as db:
            g = self._add_grievance(db, "HF-P3-3", status="SUBMITTED")
            outbox = WorkflowOutbox(
                idempotency_key="outbox-test-1",
                event_type="RUN_WORKFLOW",
                grievance_id=g.id,
                payload={"classification_confidence": 0.92},
                status="PENDING",
            )
            db.add(outbox)
            db.commit()

            summary = process_pending_outbox(db, embedding_provider=_FakeEmbeddingProvider())
            self.assertEqual(summary["succeeded"], 1)
            self.assertEqual(summary["failed"], 0)
            self.assertEqual(db.get(WorkflowOutbox, outbox.id).status, "SUCCEEDED")

            # Re-running worker does not reprocess succeeded events
            second = process_pending_outbox(db, embedding_provider=_FakeEmbeddingProvider())
            self.assertEqual(second["scanned"], 0)

            # Live sanitized trace recorded without phone number
            traces = get_local_traces(limit=5)
            self.assertGreaterEqual(len(traces), 1)
            self.assertNotIn("9876543210", str(traces[0]))


if __name__ == "__main__":
    unittest.main()
