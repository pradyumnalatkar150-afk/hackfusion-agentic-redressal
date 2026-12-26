"""Comprehensive tests for the Deterministic Policy Engine."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.models import Base, Department, GrievanceCategory, OperationalAuditLog  # noqa: E402
from app.services.policy_engine import (  # noqa: E402
    DecisionStatus,
    PolicyAction,
    evaluate_policy,
)


class TestDeterministicPolicyEngine(unittest.TestCase):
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
                        department_name="Women Support Cell",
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
                        ai_auto_close_allowed=True,  # even if misconfigured in DB!
                        human_review_required=False,
                    ),
                    GrievanceCategory(
                        category_id="C099",
                        category="Identity Protected",
                        subcategory="Whistleblower",
                        department_id="D017",
                        default_priority="HIGH",
                        sla_days=2,
                        sensitive=False,
                        identity_hiding=True,
                        ai_auto_close_allowed=True,
                        human_review_required=False,
                    ),
                ]
            )
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_sensitive_category_can_never_auto_resolve(self) -> None:
        with self.SessionFactory() as db:
            decision = evaluate_policy(
                db,
                proposed_action=PolicyAction.AUTO_RESOLVE,
                category_id="C017",
                classification_confidence=1.0,
                rag_similarity_score=1.0,
            )
            self.assertEqual(decision.decision_status, DecisionStatus.DENIED)
            self.assertEqual(decision.permitted_action, PolicyAction.HUMAN_REVIEW)
            self.assertTrue(decision.human_review_required)
            self.assertIn("SENSITIVE_AUTO_RESOLVE_FORBIDDEN", decision.reason_codes)
            self.assertIn("IDENTITY_HIDING_AUTO_RESOLVE_FORBIDDEN", decision.reason_codes)
            self.assertEqual(
                db.scalar(select(func.count()).select_from(OperationalAuditLog)), 1
            )

    def test_identity_hiding_can_never_auto_resolve(self) -> None:
        with self.SessionFactory() as db:
            decision = evaluate_policy(
                db,
                proposed_action=PolicyAction.AUTO_RESOLVE,
                category_id="C099",
                classification_confidence=0.99,
            )
            self.assertEqual(decision.decision_status, DecisionStatus.DENIED)
            self.assertTrue(decision.human_review_required)
            self.assertIn("IDENTITY_HIDING_AUTO_RESOLVE_FORBIDDEN", decision.reason_codes)

    def test_threshold_boundaries(self) -> None:
        with self.SessionFactory() as db:
            # Just below AUTO_ROUTE threshold (0.75)
            d_low = evaluate_policy(
                db,
                proposed_action=PolicyAction.AUTO_ROUTE,
                category_id="C001",
                classification_confidence=0.749,
            )
            self.assertEqual(d_low.decision_status, DecisionStatus.DENIED)
            self.assertTrue(d_low.human_review_required)

            # Exactly at AUTO_ROUTE threshold (0.75)
            d_route = evaluate_policy(
                db,
                proposed_action=PolicyAction.AUTO_ROUTE,
                category_id="C001",
                classification_confidence=0.75,
            )
            self.assertEqual(d_route.decision_status, DecisionStatus.ALLOWED)
            self.assertEqual(d_route.permitted_action, PolicyAction.AUTO_ROUTE)
            self.assertIn(
                "RULE_AUTO_ROUTE_DOES_NOT_AUTHORIZE_RESOLVE", d_route.relevant_policy_rules
            )

            # AUTO_ROUTE allowed does NOT allow AUTO_RESOLVE below 0.90
            d_res_low = evaluate_policy(
                db,
                proposed_action=PolicyAction.AUTO_RESOLVE,
                category_id="C001",
                classification_confidence=0.899,
            )
            self.assertEqual(d_res_low.decision_status, DecisionStatus.DENIED)

            # Exactly at AUTO_RESOLVE threshold (0.90) for non-sensitive category
            d_res_ok = evaluate_policy(
                db,
                proposed_action=PolicyAction.AUTO_RESOLVE,
                category_id="C001",
                classification_confidence=0.90,
            )
            self.assertEqual(d_res_ok.decision_status, DecisionStatus.ALLOWED)
            self.assertEqual(d_res_ok.permitted_action, PolicyAction.AUTO_RESOLVE)

    def test_rag_similarity_cannot_independently_authorize_resolution(self) -> None:
        with self.SessionFactory() as db:
            decision = evaluate_policy(
                db,
                proposed_action=PolicyAction.AUTO_RESOLVE,
                category_id="C001",
                classification_confidence=None,
                rag_similarity_score=0.99,
            )
            self.assertEqual(decision.decision_status, DecisionStatus.DENIED)
            self.assertIn("RAG_SIMILARITY_CANNOT_AUTHORIZE_RESOLUTION", decision.reason_codes)

    def test_missing_mandatory_info_requests_clarification(self) -> None:
        with self.SessionFactory() as db:
            decision = evaluate_policy(
                db,
                proposed_action=PolicyAction.AUTO_ROUTE,
                category_id="C001",
                classification_confidence=0.95,
                missing_mandatory_fields=["broad_location_locality"],
            )
            self.assertEqual(decision.decision_status, DecisionStatus.DENIED)
            self.assertEqual(decision.permitted_action, PolicyAction.REQUEST_CLARIFICATION)

    def test_unknown_category_fails_safe(self) -> None:
        with self.SessionFactory() as db:
            decision = evaluate_policy(
                db,
                proposed_action=PolicyAction.AUTO_RESOLVE,
                category_id="DOES_NOT_EXIST",
                classification_confidence=0.99,
            )
            self.assertEqual(decision.decision_status, DecisionStatus.DENIED)
            self.assertEqual(decision.permitted_action, PolicyAction.HUMAN_REVIEW)
            self.assertTrue(decision.human_review_required)
            self.assertIn("CATEGORY_METADATA_UNAVAILABLE", decision.reason_codes)


if __name__ == "__main__":
    unittest.main()
