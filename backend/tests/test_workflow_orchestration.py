"""End-to-end tests for LangGraph-compatible Agentic Workflow Orchestration."""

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

from app.agents.grievance_workflow import (  # noqa: E402
    resume_grievance_workflow,
    run_grievance_workflow,
)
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
    OperationalHumanReview,
)


class _DummyEmbeddingProvider:
    model = "fake-wf-v1"
    dimensions = 4

    def embed(self, text: str) -> list[float]:
        return [0.5, 0.5, 0.0, 0.0]


class TestWorkflowOrchestration(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionFactory = sessionmaker(bind=self.engine, class_=Session)
        self.emb = _DummyEmbeddingProvider()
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
                        default_assignee="Public Works Department - Duty Officer (Demo)",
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
                        default_assignee="District Women Support Cell - Duty Officer (Demo)",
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
        self, db: Session, ref: str, *, cat_id: str, dept_id: str, sensitive: bool = False
    ) -> OperationalGrievance:
        g = OperationalGrievance(
            reference_number=ref,
            complaint_text="Test complaint",
            category_id=cat_id,
            department_id=dept_id,
            broad_location_taluka="Nanded",
            broad_location_locality="CIDCO",
            status="SUBMITTED",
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
        self.assertIn("/api/v1/workflows/grievances/{grievance_id}/run", paths)
        self.assertIn("/api/v1/workflows/{run_id}", paths)
        self.assertIn("/api/v1/workflows/{run_id}/resume", paths)

    def test_normal_grievance_completes_with_assignment_and_simulated_notice(self) -> None:
        with self.SessionFactory() as db:
            g = self._add_grievance(db, "HF-WF-1", cat_id="C001", dept_id="D001")
            run = run_grievance_workflow(
                db, grievance_id=g.id, classification_confidence=0.90, embedding_provider=self.emb
            )
            self.assertEqual(run.status, "COMPLETED")
            self.assertIn("ASSIGN_DEPARTMENT", run.state_json["executed_actions"])
            self.assertIn("CREATE_SIMULATED_NOTIFICATION", run.state_json["executed_actions"])
            self.assertEqual(
                run.state_json["recommended_assignee"],
                "Public Works Department - Duty Officer (Demo)",
            )
            # Centralized policy-checked action_executions records created
            self.assertEqual(
                db.scalar(select(func.count()).select_from(ActionExecution)), 2
            )
            self.assertEqual(
                db.scalar(select(func.count()).select_from(OperationalGrievanceAssignment)), 1
            )
            notif = db.scalar(select(Notification))
            self.assertIsNotNone(notif)
            self.assertTrue(notif.is_simulated)
            self.assertEqual(notif.status, "simulated")
            # All 10 non-paused nodes completed in LangGraph StateGraph
            self.assertIn("classification_node", run.completed_nodes)
            self.assertIn("category_master_lookup_node", run.completed_nodes)
            self.assertIn("rag_evidence_retrieval_node", run.completed_nodes)
            self.assertIn("audit_and_response_node", run.completed_nodes)

    def test_sensitive_grievance_pauses_and_resumes_safely(self) -> None:
        with self.SessionFactory() as db:
            g = self._add_grievance(
                db, "HF-WF-2", cat_id="C017", dept_id="D017", sensitive=True
            )
            paused = run_grievance_workflow(
                db, grievance_id=g.id, classification_confidence=0.99, embedding_provider=self.emb
            )
            self.assertEqual(paused.status, "WAITING_HUMAN_REVIEW")
            self.assertEqual(paused.current_node, "human_review_node")
            self.assertEqual(db.get(OperationalGrievance, g.id).status, "UNDER_REVIEW")
            self.assertEqual(
                db.scalar(select(func.count()).select_from(OperationalHumanReview)), 1
            )

            # Resume after human review approval
            resumed = resume_grievance_workflow(
                db,
                run_id=paused.id,
                decision="APPROVE",
                reviewer_id="officer-wsc-1",
                reviewer_notes="Reviewed and approved for women support cell.",
                embedding_provider=self.emb,
            )
            self.assertEqual(resumed.status, "COMPLETED")
            self.assertEqual(resumed.state_json["reviewer_decision"], "APPROVE")
            # Sensitive grievance is NEVER automatically closed
            self.assertNotIn(db.get(OperationalGrievance, g.id).status, {"RESOLVED", "CLOSED"})
            # Audit trail recorded
            self.assertGreaterEqual(
                db.scalar(select(func.count()).select_from(OperationalAuditLog)), 3
            )

    def test_low_confidence_pauses_for_human_review(self) -> None:
        with self.SessionFactory() as db:
            g = self._add_grievance(db, "HF-WF-3", cat_id="C001", dept_id="D001")
            run = run_grievance_workflow(
                db, grievance_id=g.id, classification_confidence=0.40, embedding_provider=self.emb
            )
            self.assertEqual(run.status, "WAITING_HUMAN_REVIEW")
            self.assertTrue(run.state_json["human_review_required"])

    def test_missing_confidence_fails_safe_to_human_review(self) -> None:
        with self.SessionFactory() as db:
            g = self._add_grievance(db, "HF-WF-4", cat_id="C001", dept_id="D001")
            run = run_grievance_workflow(
                db, grievance_id=g.id, classification_confidence=None, embedding_provider=self.emb
            )
            self.assertEqual(run.status, "WAITING_HUMAN_REVIEW")
            self.assertIn("MISSING_CLASSIFICATION_CONFIDENCE", run.state_json["human_review_reasons"])


if __name__ == "__main__":
    unittest.main()
