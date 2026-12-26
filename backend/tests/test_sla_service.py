"""Tests for Predictive SLA Intelligence and Proactive Alerts."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    Base,
    Department,
    GrievanceCategory,
    OperationalAuditLog,
    OperationalGrievance,
    SLAAlert,
)
from app.services.sla_service import (  # noqa: E402
    acknowledge_alert,
    assess_grievance_sla,
    evaluate_all_active_slas,
    get_department_performance,
)


class TestSLAService(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionFactory = sessionmaker(bind=self.engine, class_=Session)
        self.now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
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
                    default_priority="HIGH",
                    sla_days=4,
                    sensitive=False,
                    identity_hiding=False,
                    ai_auto_close_allowed=True,
                    human_review_required=False,
                )
            )
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()

    def _add_op(
        self,
        db: Session,
        ref: str,
        *,
        days_ago: float = 1.0,
        sla_days: int = 4,
        status: str = "SUBMITTED",
        priority: str = "HIGH",
    ) -> OperationalGrievance:
        submitted = self.now - timedelta(days=days_ago)
        g = OperationalGrievance(
            reference_number=ref,
            complaint_text="Road issue",
            category_id="C001",
            department_id="D001",
            broad_location_taluka="Nanded",
            broad_location_locality="CIDCO",
            status=status,
            priority=priority,
            sla_days=sla_days,
            sla_due_at=(submitted + timedelta(days=sla_days)) if sla_days > 0 else None,
            sensitive=False,
            identity_hiding=False,
            human_review_required=False,
            ai_auto_close_allowed=False,
            submitted_at=submitted,
        )
        db.add(g)
        db.commit()
        db.refresh(g)
        return g

    def test_routes_registered(self) -> None:
        paths = set(app.openapi()["paths"].keys())
        self.assertIn("/api/v1/sla/overview", paths)
        self.assertIn("/api/v1/sla/at-risk", paths)
        self.assertIn("/api/v1/sla/grievances/{grievance_id}", paths)
        self.assertIn("/api/v1/sla/department-performance", paths)
        self.assertIn("/api/v1/sla/alerts/{alert_id}/acknowledge", paths)

    def test_states_active_approaching_breached_resolved_and_unknown(self) -> None:
        with self.SessionFactory() as db:
            g_active = self._add_op(db, "HF-1", days_ago=0.5, sla_days=4, priority="LOW")
            g_app = self._add_op(db, "HF-2", days_ago=3.5, sla_days=4, priority="HIGH")
            g_breach = self._add_op(db, "HF-3", days_ago=5.0, sla_days=4, priority="CRITICAL")
            g_res = self._add_op(db, "HF-4", days_ago=5.0, sla_days=4, status="RESOLVED")
            g_unk = self._add_op(db, "HF-5", days_ago=1.0, sla_days=0)

            a_active = assess_grievance_sla(db, g_active, now=self.now)
            self.assertEqual(a_active.sla_state, "ACTIVE")
            self.assertEqual(a_active.risk_level, "LOW")
            self.assertEqual(a_active.risk_score_type, "rule_based_score")

            a_app = assess_grievance_sla(db, g_app, now=self.now)
            self.assertEqual(a_app.sla_state, "APPROACHING_DEADLINE")
            self.assertIn(a_app.risk_level, {"MEDIUM", "HIGH"})

            a_breach = assess_grievance_sla(db, g_breach, now=self.now)
            self.assertEqual(a_breach.sla_state, "BREACHED")
            self.assertTrue(a_breach.predicted_breach)
            self.assertEqual(a_breach.risk_level, "CRITICAL")

            a_res = assess_grievance_sla(db, g_res, now=self.now)
            self.assertEqual(a_res.sla_state, "RESOLVED")
            self.assertEqual(a_res.risk_score, 0.0)
            self.assertFalse(a_res.predicted_breach)

            a_unk = assess_grievance_sla(db, g_unk, now=self.now)
            self.assertEqual(a_unk.sla_state, "UNKNOWN_SLA")
            self.assertEqual(a_unk.risk_level, "MEDIUM")

    def test_proactive_alerts_idempotent_and_acknowledgeable(self) -> None:
        with self.SessionFactory() as db:
            self._add_op(db, "HF-10", days_ago=3.6, sla_days=4, priority="HIGH")
            first = evaluate_all_active_slas(db, now=self.now)
            self.assertEqual(first["alerts_created"], 1)

            # Re-running batch must not create duplicate active alert
            second = evaluate_all_active_slas(db, now=self.now)
            self.assertEqual(second["alerts_created"], 0)
            self.assertEqual(db.scalar(select(func.count()).select_from(SLAAlert)), 1)

            alert = db.scalar(select(SLAAlert))
            acked = acknowledge_alert(
                db, alert_id=alert.id, reviewer_id="officer-1", notes="Escalated internally."
            )
            self.assertEqual(acked.alert_status, "ACKNOWLEDGED")
            self.assertEqual(
                db.scalar(select(func.count()).select_from(OperationalAuditLog)), 2
            )

    def test_insufficient_historical_data_returns_no_fabricated_rate(self) -> None:
        with self.SessionFactory() as db:
            perf = get_department_performance(db)
            self.assertEqual(perf, [])


if __name__ == "__main__":
    unittest.main()
