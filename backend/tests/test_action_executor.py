"""Tests for Controlled Autonomous Action Execution & Simulated Notification Engine."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    ActionExecution,
    Base,
    Department,
    GrievanceCategory,
    Notification,
    OperationalAuditLog,
    OperationalGrievance,
    OperationalGrievanceAssignment,
)
from app.services.action_executor import execute_action  # noqa: E402


class TestActionExecutor(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionFactory = sessionmaker(bind=self.engine, class_=Session)
        with self.SessionFactory() as db:
            db.add_all(
                [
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
                    ),
                    Department(
                        department_id="D017",
                        department_name="District Women Support Cell",
                        service_scope="Women safety",
                        jurisdiction_type="District-wide",
                        jurisdiction_mapping="Nanded",
                        contact_email_demo="demo-wsc@example.invalid",
                        contact_channel="Mock",
                        mock_webhook_id="MOCK-D017",
                        is_real_contact=False,
                    ),
                ]
            )
            db.add_all(
                [
                    GrievanceCategory(
                        category_id="C001",
                        category="Roads",
                        subcategory="Potholes",
                        department_id="D001",
                        default_priority="HIGH",
                        sla_days=5,
                        sensitive=False,
                        identity_hiding=False,
                        ai_auto_close_allowed=True,
                        human_review_required=False,
                    ),
                    GrievanceCategory(
                        category_id="C017",
                        category="Women and Child Welfare",
                        subcategory="Women safety",
                        department_id="D017",
                        default_priority="CRITICAL",
                        sla_days=1,
                        sensitive=True,
                        identity_hiding=True,
                        ai_auto_close_allowed=False,
                        human_review_required=True,
                    ),
                ]
            )
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()

    def _add_grievance(
        self, db: Session, ref: str, *, cat_id: str, dept_id: str, sensitive: bool = False, status: str = "SUBMITTED"
    ) -> OperationalGrievance:
        g = OperationalGrievance(
            reference_number=ref,
            complaint_text="Test complaint",
            category_id=cat_id,
            department_id=dept_id,
            broad_location_taluka="Nanded",
            broad_location_locality="CIDCO",
            status=status,
            priority="CRITICAL" if sensitive else "HIGH",
            sla_days=1 if sensitive else 5,
            sensitive=sensitive,
            identity_hiding=sensitive,
            human_review_required=sensitive,
            ai_auto_close_allowed=False,
            submitted_at=datetime.now(timezone.utc),
        )
        db.add(g)
        db.commit()
        db.refresh(g)
        return g

    def test_routes_registered(self) -> None:
        paths = set(app.openapi()["paths"].keys())
        self.assertIn("/api/v1/actions/execute", paths)
        self.assertIn("/api/v1/actions/{action_id}", paths)
        self.assertIn("/api/v1/grievances/{grievance_id}/actions", paths)
        self.assertIn("/api/v1/notifications", paths)
        self.assertIn("/api/v1/notifications/{notification_id}", paths)

    def test_valid_assignment_and_idempotent_replay(self) -> None:
        with self.SessionFactory() as db:
            g = self._add_grievance(db, "HF-ACT-1", cat_id="C001", dept_id="D001")
            rec, replayed = execute_action(
                db,
                grievance_id=g.id,
                action_type="ASSIGN_DEPARTMENT",
                idempotency_key="assign-hf-act-1",
                payload={"department_id": "D001"},
                classification_confidence=0.90,
            )
            self.assertFalse(replayed)
            self.assertEqual(rec.execution_status, "SUCCEEDED")

            # Retry with same idempotency_key -> replayed without duplicate rows
            rec2, replayed2 = execute_action(
                db,
                grievance_id=g.id,
                action_type="ASSIGN_DEPARTMENT",
                idempotency_key="assign-hf-act-1",
                payload={"department_id": "D001"},
                classification_confidence=0.90,
            )
            self.assertTrue(replayed2)
            self.assertEqual(rec2.id, rec.id)
            self.assertEqual(
                db.scalar(select(func.count()).select_from(OperationalGrievanceAssignment)), 1
            )
            self.assertEqual(
                db.scalar(select(func.count()).select_from(ActionExecution)), 1
            )

    def test_invalid_department_fails_safely_and_records_audit(self) -> None:
        with self.SessionFactory() as db:
            g = self._add_grievance(db, "HF-ACT-2", cat_id="C001", dept_id="D001")
            rec, _ = execute_action(
                db,
                grievance_id=g.id,
                action_type="ASSIGN_DEPARTMENT",
                idempotency_key="assign-bad-dept",
                payload={"department_id": "FAKE-DEPT"},
                classification_confidence=0.90,
            )
            self.assertEqual(rec.execution_status, "FAILED")
            self.assertIn("Invalid department_id", rec.error_details or "")
            self.assertEqual(
                db.scalar(select(func.count()).select_from(OperationalGrievanceAssignment)), 0
            )
            self.assertGreaterEqual(
                db.scalar(select(func.count()).select_from(OperationalAuditLog)), 1
            )

    def test_sensitive_auto_close_strictly_denied(self) -> None:
        with self.SessionFactory() as db:
            g = self._add_grievance(
                db, "HF-ACT-3", cat_id="C017", dept_id="D017", sensitive=True, status="IN_PROGRESS"
            )
            rec, _ = execute_action(
                db,
                grievance_id=g.id,
                action_type="UPDATE_STATUS",
                idempotency_key="close-sensitive-attempt",
                payload={"new_status": "CLOSED"},
                classification_confidence=0.99,
                human_approved=False,
            )
            self.assertEqual(rec.execution_status, "DENIED")
            self.assertEqual(rec.authorization_result, "DENIED")
            self.assertEqual(db.get(OperationalGrievance, g.id).status, "IN_PROGRESS")

    def test_prohibited_status_transition_rejected(self) -> None:
        with self.SessionFactory() as db:
            g = self._add_grievance(db, "HF-ACT-4", cat_id="C001", dept_id="D001", status="SUBMITTED")
            rec, _ = execute_action(
                db,
                grievance_id=g.id,
                action_type="UPDATE_STATUS",
                idempotency_key="bad-transition-1",
                payload={"new_status": "CLOSED"},
                classification_confidence=0.95,
            )
            self.assertEqual(rec.execution_status, "FAILED")
            self.assertIn("Invalid status transition", rec.error_details or "")
            self.assertEqual(db.get(OperationalGrievance, g.id).status, "SUBMITTED")

    def test_simulated_notification_channels_never_send_real_messages(self) -> None:
        with self.SessionFactory() as db:
            g = self._add_grievance(db, "HF-ACT-5", cat_id="C001", dept_id="D001")
            for idx, ch in enumerate(("MOCK_EMAIL", "MOCK_SMS", "MOCK_WHATSAPP")):
                rec, _ = execute_action(
                    db,
                    grievance_id=g.id,
                    action_type="CREATE_NOTIFICATION",
                    idempotency_key=f"notif-{idx}-{ch}",
                    payload={"channel": ch, "template_key": "ROUTED", "recipient_type": "CITIZEN_DEMO"},
                    classification_confidence=0.90,
                )
                self.assertEqual(rec.execution_status, "SUCCEEDED")
                self.assertTrue(rec.result_details["is_simulated"])

            notifs = list(db.scalars(select(Notification)).all())
            self.assertEqual(len(notifs), 3)
            for n in notifs:
                self.assertTrue(n.is_simulated)
                self.assertEqual(n.status, "simulated")
                self.assertTrue(n.recipient_demo.startswith("SIMULATED:"))


if __name__ == "__main__":
    unittest.main()
