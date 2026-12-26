"""Tests for Intelligent Duplicate Detection and Incident Grouping."""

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
    IncidentMember,
    OperationalAuditLog,
    OperationalGrievance,
    OperationalIncident,
)
from app.services.duplicate_service import detect_and_group_duplicates, score_pair  # noqa: E402


class _FakeEmbeddingProvider:
    model = "fake-dup-v1"
    dimensions = 4

    def embed(self, text: str) -> list[float]:
        lower = text.lower()
        if "water" in lower or "pipe" in lower:
            return [0.95, 0.1, 0.0, 0.0]
        if "garbage" in lower or "waste" in lower:
            return [0.0, 0.95, 0.1, 0.0]
        if "road" in lower or "pothole" in lower:
            return [0.0, 0.0, 0.95, 0.1]
        return [0.5, 0.5, 0.0, 0.0]


class TestDuplicateGrouping(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionFactory = sessionmaker(bind=self.engine, class_=Session)
        self.provider = _FakeEmbeddingProvider()
        self.now = datetime.now(timezone.utc)
        with self.SessionFactory() as db:
            db.add(
                Department(
                    department_id="D002",
                    department_name="Water Supply Department",
                    service_scope="Water",
                    jurisdiction_type="District-wide",
                    jurisdiction_mapping="Nanded",
                    contact_email_demo="demo-water@example.invalid",
                    contact_channel="Mock",
                    mock_webhook_id="MOCK-D002",
                    is_real_contact=False,
                )
            )
            db.add_all(
                [
                    GrievanceCategory(
                        category_id="C003",
                        category="Water Supply",
                        subcategory="Pipeline leakage",
                        department_id="D002",
                        default_priority="HIGH",
                        sla_days=3,
                        sensitive=False,
                        identity_hiding=False,
                        ai_auto_close_allowed=True,
                        human_review_required=False,
                    ),
                    GrievanceCategory(
                        category_id="C007",
                        category="Sanitation",
                        subcategory="Waste",
                        department_id="D002",
                        default_priority="MEDIUM",
                        sla_days=4,
                        sensitive=False,
                        identity_hiding=False,
                        ai_auto_close_allowed=True,
                        human_review_required=False,
                    ),
                ]
            )
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()

    def _add_grievance(
        self,
        db: Session,
        ref: str,
        text: str,
        *,
        cat_id: str = "C003",
        taluka: str = "Nanded",
        locality: str = "Vazirabad",
        days_ago: int = 0,
    ) -> OperationalGrievance:
        g = OperationalGrievance(
            reference_number=ref,
            complaint_text=text,
            category_id=cat_id,
            department_id="D002",
            broad_location_taluka=taluka,
            broad_location_locality=locality,
            status="SUBMITTED",
            priority="HIGH",
            sla_days=3,
            sensitive=False,
            identity_hiding=False,
            human_review_required=False,
            ai_auto_close_allowed=False,
            submitted_at=self.now - timedelta(days=days_ago),
        )
        db.add(g)
        db.commit()
        db.refresh(g)
        return g

    def test_routes_registered(self) -> None:
        paths = set(app.openapi()["paths"].keys())
        self.assertIn("/api/v1/incidents/detect-duplicates", paths)
        self.assertIn("/api/v1/incidents/{incident_id}", paths)
        self.assertIn("/api/v1/incidents/{incident_id}/members", paths)

    def test_same_issue_same_locality_close_dates_groups_without_deleting(self) -> None:
        with self.SessionFactory() as db:
            g1 = self._add_grievance(db, "HF-2026-0001", "Water pipe leaking outside gate")
            g2 = self._add_grievance(db, "HF-2026-0002", "Water pipe leak near gate", days_ago=1)

            res = detect_and_group_duplicates(db, grievance_id=g2.id, provider=self.provider)
            self.assertEqual(res.decision, "MATCH_ASSOCIATE")
            self.assertIsNotNone(res.incident_id)

            # Repeat call must not create duplicate incident_members rows
            res2 = detect_and_group_duplicates(db, grievance_id=g2.id, provider=self.provider)
            self.assertEqual(res2.incident_id, res.incident_id)

            self.assertEqual(
                db.scalar(select(func.count()).select_from(OperationalGrievance)), 2
            )
            self.assertEqual(
                db.scalar(select(func.count()).select_from(OperationalIncident)), 1
            )
            self.assertEqual(
                db.scalar(select(func.count()).select_from(IncidentMember)), 2
            )
            # Audit logs created for both runs
            self.assertEqual(
                db.scalar(select(func.count()).select_from(OperationalAuditLog)), 2
            )
            # Both grievances remain intact with original reference numbers
            refs = set(db.scalars(select(IncidentMember.grievance_reference_number)).all())
            self.assertEqual(refs, {g1.reference_number, g2.reference_number})

    def test_non_matching_cases(self) -> None:
        with self.SessionFactory() as db:
            base = self._add_grievance(db, "HF-2026-0010", "Water pipe leaking")
            # Different taluka (contradictory location)
            diff_taluka = self._add_grievance(
                db, "HF-2026-0011", "Water pipe leaking", taluka="Kinwat", locality="Islapur"
            )
            _, _, dec_loc, _ = score_pair(base, diff_taluka, 0.99)
            self.assertEqual(dec_loc, "NO_MATCH")

            # Same locality, unrelated issue
            unrelated = self._add_grievance(
                db, "HF-2026-0012", "Garbage not collected", cat_id="C007"
            )
            _, _, dec_unrel, _ = score_pair(base, unrelated, 0.05)
            self.assertEqual(dec_unrel, "NO_MATCH")

            # Ambiguous match (same taluka, different locality, high similarity)
            diff_loc_same_taluka = self._add_grievance(
                db, "HF-2026-0013", "Water pipe leaking", taluka="Nanded", locality="Taroda"
            )
            _, _, dec_amb, _ = score_pair(base, diff_loc_same_taluka, 0.90)
            self.assertEqual(dec_amb, "AMBIGUOUS_HUMAN_REVIEW")


if __name__ == "__main__":
    unittest.main()
