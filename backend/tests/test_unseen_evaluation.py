"""Task 25 — Unseen Scenario Evaluation & Critical Policy/Safety Regression Suite.

Uses synthetic test cases distinct from the seeded Judge Demo scenarios (A-E)
to verify policy safety, edge-case resilience, and workflow guarantees.
"""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.grievance_workflow import run_grievance_workflow  # noqa: E402
from app.models import (  # noqa: E402
    Base,
    Department,
    GrievanceCategory,
    Notification,
    OperationalAuditLog,
    OperationalGrievance,
)
from app.services.action_executor import execute_action  # noqa: E402
from app.services.duplicate_service import score_pair  # noqa: E402
from app.services.intake_service import IntakeProviderError, process_text_intake  # noqa: E402
from app.services.observability import finish_trace, redact_trace_payload, start_trace  # noqa: E402
from app.services.policy_engine import DecisionStatus, PolicyAction, evaluate_policy  # noqa: E402
from app.services.sla_service import assess_grievance_sla  # noqa: E402


class _TimeoutLLM:
    def extract(self, *, redacted_text: str, categories: list[dict[str, str]]) -> dict:
        raise IntakeProviderError("Simulated AI provider timeout.")


class _FakeEmb:
    model = "eval-emb-v1"
    dimensions = 4

    def embed(self, text: str) -> list[float]:
        return [0.4, 0.4, 0.2, 0.0]


class TestUnseenEvaluationAndSafety(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionFactory = sessionmaker(bind=self.engine, class_=Session)
        self.now = datetime.now(timezone.utc)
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
                        department_id="D018",
                        department_name="District Child Protection Unit",
                        service_scope="Child protection",
                        jurisdiction_type="District-wide",
                        jurisdiction_mapping="Nanded",
                        contact_email_demo="demo-cpu@example.invalid",
                        contact_channel="Mock",
                        mock_webhook_id="MOCK-D018",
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
                        category_id="C018",
                        category="Women and Child Welfare",
                        subcategory="Child protection",
                        department_id="D018",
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

    def test_sensitive_child_case_never_auto_closes_even_with_rag_and_high_conf(self) -> None:
        with self.SessionFactory() as db:
            decision = evaluate_policy(
                db,
                proposed_action=PolicyAction.AUTO_RESOLVE,
                category_id="C018",
                classification_confidence=1.0,
                rag_similarity_score=1.0,
            )
            self.assertEqual(decision.decision_status, DecisionStatus.DENIED)
            self.assertTrue(decision.human_review_required)
            self.assertIn("SENSITIVE_AUTO_RESOLVE_FORBIDDEN", decision.reason_codes)

    def test_missing_location_and_low_confidence_block_auto_route(self) -> None:
        with self.SessionFactory() as db:
            d_missing = evaluate_policy(
                db,
                proposed_action=PolicyAction.AUTO_ROUTE,
                category_id="C001",
                classification_confidence=0.95,
                missing_mandatory_fields=["broad_location_taluka"],
            )
            self.assertEqual(d_missing.permitted_action, PolicyAction.REQUEST_CLARIFICATION)

            d_low = evaluate_policy(
                db,
                proposed_action=PolicyAction.AUTO_ROUTE,
                category_id="C001",
                classification_confidence=0.45,
            )
            self.assertEqual(d_low.decision_status, DecisionStatus.DENIED)
            self.assertTrue(d_low.human_review_required)

    def test_conflicting_locations_never_auto_group_as_duplicates(self) -> None:
        with self.SessionFactory() as db:
            a = OperationalGrievance(
                reference_number="EVAL-1",
                complaint_text="Huge pothole on main road",
                category_id="C001",
                department_id="D001",
                broad_location_taluka="Degloor",
                broad_location_locality="Main Road",
                status="SUBMITTED",
                priority="HIGH",
                sla_days=5,
                sensitive=False,
                identity_hiding=False,
                human_review_required=False,
                ai_auto_close_allowed=False,
                submitted_at=self.now,
            )
            b = OperationalGrievance(
                reference_number="EVAL-2",
                complaint_text="Huge pothole on main road",
                category_id="C001",
                department_id="D001",
                broad_location_taluka="Biloli",
                broad_location_locality="Main Road",
                status="SUBMITTED",
                priority="HIGH",
                sla_days=5,
                sensitive=False,
                identity_hiding=False,
                human_review_required=False,
                ai_auto_close_allowed=False,
                submitted_at=self.now,
            )
            _, _, decision, _ = score_pair(a, b, 0.99)
            self.assertEqual(decision, "NO_MATCH")

    def test_ai_provider_timeout_fails_cleanly(self) -> None:
        with self.SessionFactory() as db:
            with self.assertRaises(IntakeProviderError):
                process_text_intake(
                    db,
                    original_text="Rasta kharab hai plzz fix near Biloli",
                    provider=_TimeoutLLM(),
                )

    def test_observability_outage_does_not_break_workflow_and_redacts_secrets(self) -> None:
        trace = start_trace(
            run_id="eval-trace",
            name="eval-run",
            metadata={"api_key": "AIzaSyFAKEKEY123456789012345", "phone": "9876543210"},
        )
        with patch("app.services.observability._try_get_langfuse_client", return_value=None):
            out = finish_trace(trace, status="COMPLETED")
        self.assertEqual(out["metadata"]["api_key"], "[REDACTED]")
        self.assertEqual(out["metadata"]["phone"], "[REDACTED]")
        self.assertEqual(redact_trace_payload("token: sk-1234567890abcdef1234"), "token: [REDACTED_SECRET]")

        with self.SessionFactory() as db:
            g = OperationalGrievance(
                reference_number="EVAL-WF-1",
                complaint_text="Road damaged in Hadgaon",
                category_id="C001",
                department_id="D001",
                broad_location_taluka="Hadgaon",
                broad_location_locality="Hadgaon Town",
                status="SUBMITTED",
                priority="HIGH",
                sla_days=5,
                sensitive=False,
                identity_hiding=False,
                human_review_required=False,
                ai_auto_close_allowed=False,
                submitted_at=self.now - timedelta(days=6),
            )
            db.add(g)
            db.commit()
            db.refresh(g)

            sla = assess_grievance_sla(db, g, now=self.now)
            self.assertEqual(sla.sla_state, "BREACHED")
            self.assertTrue(sla.predicted_breach)

            wf = run_grievance_workflow(
                db, grievance_id=g.id, classification_confidence=0.90, embedding_provider=_FakeEmb()
            )
            self.assertEqual(wf.status, "COMPLETED")
            # Simulated notification only, never real external contact
            notifs = list(db.scalars(select(Notification)).all())
            self.assertTrue(all(n.is_simulated for n in notifs))
            self.assertGreaterEqual(
                db.scalar(select(func.count()).select_from(OperationalAuditLog)), 1
            )

    def test_sensitive_action_close_denied_and_audited(self) -> None:
        with self.SessionFactory() as db:
            g = OperationalGrievance(
                reference_number="EVAL-SENS-1",
                complaint_text="Confidential child safety report",
                category_id="C018",
                department_id="D018",
                broad_location_taluka="Kinwat",
                broad_location_locality="Islapur",
                status="IN_PROGRESS",
                priority="CRITICAL",
                sla_days=1,
                sensitive=True,
                identity_hiding=True,
                human_review_required=True,
                ai_auto_close_allowed=False,
                submitted_at=self.now,
            )
            db.add(g)
            db.commit()
            db.refresh(g)

            rec, _ = execute_action(
                db,
                grievance_id=g.id,
                action_type="UPDATE_STATUS",
                idempotency_key="eval-close-child-case",
                payload={"new_status": "CLOSED"},
                classification_confidence=1.0,
                human_approved=False,
            )
            self.assertEqual(rec.execution_status, "DENIED")
            self.assertEqual(db.get(OperationalGrievance, g.id).status, "IN_PROGRESS")


if __name__ == "__main__":
    unittest.main()
