"""Tests for GrievAI Observability Redaction and Judge Demo Mode."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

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
    IncidentMember,
    OperationalGrievance,
)
from app.services.demo_service import (  # noqa: E402
    list_scenarios,
    reset_demo_data,
    run_demo_scenario,
)
from app.services.observability import (  # noqa: E402
    add_span,
    finish_trace,
    get_observability_status,
    redact_trace_payload,
    start_trace,
)


class TestObservabilityAndDemo(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionFactory = sessionmaker(bind=self.engine, class_=Session)

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_routes_registered(self) -> None:
        paths = set(app.openapi()["paths"].keys())
        for expected in (
            "/api/v1/demo/scenarios",
            "/api/v1/demo/scenarios/{scenario_id}/run",
            "/api/v1/demo/reset",
            "/api/v1/demo/runs",
            "/api/v1/demo/runs/{run_id}",
            "/api/v1/observability/status",
            "/api/v1/reviews",
            "/api/v1/audit-logs",
        ):
            self.assertIn(expected, paths)

    def test_pii_and_secret_redaction(self) -> None:
        raw = {
            "complaint_text": "Private grievance body",
            "reviewer_notes": "Internal officer note",
            "phone": "9876543210",
            "email": "citizen@example.com",
            "api_key": "sk-secret1234567890abcdef",
            "safe_note": "Call 9876543210 with postgresql+psycopg://user:pass@localhost/db",
        }
        redacted = redact_trace_payload(raw)
        self.assertEqual(redacted["complaint_text"], "[REDACTED]")
        self.assertEqual(redacted["reviewer_notes"], "[REDACTED]")
        self.assertEqual(redacted["phone"], "[REDACTED]")
        self.assertEqual(redacted["email"], "[REDACTED]")
        self.assertEqual(redacted["api_key"], "[REDACTED]")
        self.assertNotIn("9876543210", redacted["safe_note"])
        self.assertNotIn("postgresql+psycopg://", redacted["safe_note"])

    def test_trace_spans_and_provider_failure_resilience(self) -> None:
        trace = start_trace(run_id="r-1", name="test-trace", metadata={"demo_mode": True})
        span = add_span(trace, stage_name="policy_evaluation", metadata={"decision": "ALLOWED"})
        self.assertEqual(span.parent_trace_id, trace.trace_id)

        with patch("app.services.observability._try_get_langfuse_client", return_value=None):
            done = finish_trace(trace, status="COMPLETED")
        self.assertEqual(done["status"], "COMPLETED")
        self.assertFalse(done["exported_to_langfuse"])
        self.assertEqual(len(done["spans"]), 1)

        status_info = get_observability_status()
        self.assertTrue(status_info["pii_redaction_enabled"])
        self.assertFalse(status_info["private_chain_of_thought_logged"])

    def test_all_five_demo_scenarios_and_isolated_reset(self) -> None:
        self.assertEqual(len(list_scenarios()), 5)
        with self.SessionFactory() as db:
            # Seed a real non-DEMO grievance to verify reset never deletes it
            db.add(
                Department(
                    department_id="D001",
                    department_name="PWD",
                    service_scope="Roads",
                    jurisdiction_type="District-wide",
                    jurisdiction_mapping="Nanded",
                    contact_email_demo="demo@example.invalid",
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
                    sla_days=5,
                    sensitive=False,
                    identity_hiding=False,
                    ai_auto_close_allowed=True,
                    human_review_required=False,
                )
            )
            real_g = OperationalGrievance(
                reference_number="HF-REAL-0001",
                complaint_text="Real grievance must survive demo reset.",
                category_id="C001",
                department_id="D001",
                broad_location_taluka="Nanded",
                broad_location_locality="Main Road",
                status="SUBMITTED",
                priority="HIGH",
                sla_days=5,
                sensitive=False,
                identity_hiding=False,
                human_review_required=False,
                ai_auto_close_allowed=False,
                submitted_at=datetime.now(timezone.utc),
            )
            db.add(real_g)
            db.commit()

            res_a = run_demo_scenario(db, "scenario-a")
            self.assertEqual(res_a["status"], "COMPLETED")

            res_b = run_demo_scenario(db, "scenario-b")
            self.assertEqual(res_b["status"], "WAITING_HUMAN_REVIEW")
            self.assertFalse(res_b["auto_closed"])
            self.assertTrue(res_b["human_review_required"])

            res_c = run_demo_scenario(db, "scenario-c")
            self.assertEqual(res_c["duplicate_result"]["decision"], "MATCH_ASSOCIATE")
            self.assertEqual(len(res_c["reference_numbers"]), 2)
            self.assertEqual(
                db.scalar(select(func.count()).select_from(IncidentMember)), 2
            )

            res_d = run_demo_scenario(db, "scenario-d")
            self.assertIn(res_d["sla_result"]["risk_level"], {"HIGH", "CRITICAL"})
            self.assertTrue(res_d["alert_created"])

            res_e = run_demo_scenario(db, "scenario-e")
            self.assertFalse(res_e["auto_submitted"])
            self.assertEqual(res_e["intake_result"]["detected_language"], "mr")

            reset_report = reset_demo_data(db)
            self.assertGreaterEqual(reset_report["deleted_demo_grievances"], 5)
            # Real non-DEMO grievance MUST still exist
            remaining = db.scalars(select(OperationalGrievance.reference_number)).all()
            self.assertEqual(remaining, ["HF-REAL-0001"])


if __name__ == "__main__":
    unittest.main()
