"""Automated tests for Task 1: Core Backend APIs under /api/v1.

Uses an isolated in-memory SQLite database and calls FastAPI route handlers
directly (compatible with both `unittest` and `pytest`, no httpx required).
"""

from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.v1.health import api_health  # noqa: E402
from app.api.v1.history import list_historical_grievances  # noqa: E402
from app.api.v1.metrics import get_metrics  # noqa: E402
from app.api.v1.reference import list_categories, list_departments  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Department, Grievance, GrievanceCategory  # noqa: E402


class TestCoreAPIs(unittest.TestCase):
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
                        contact_channel="Mock email",
                        mock_webhook_id="MOCK-WEBHOOK-D001",
                        is_real_contact=False,
                    ),
                    Department(
                        department_id="D016",
                        department_name="Police / Public Safety Liaison",
                        service_scope="Public safety",
                        jurisdiction_type="District-wide",
                        jurisdiction_mapping="Nanded",
                        contact_email_demo="demo-safety@example.invalid",
                        contact_channel="Mock email",
                        mock_webhook_id="MOCK-WEBHOOK-D016",
                        is_real_contact=False,
                    ),
                ]
            )
            db.add_all(
                [
                    GrievanceCategory(
                        category_id="C001",
                        category="Roads and Infrastructure",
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
                        category_id="C026",
                        category="Public Safety",
                        subcategory="Threat",
                        department_id="D016",
                        default_priority="CRITICAL",
                        sla_days=1,
                        sensitive=True,
                        identity_hiding=True,
                        ai_auto_close_allowed=False,
                        human_review_required=True,
                    ),
                ]
            )
            db.add_all(
                [
                    Grievance(
                        grievance_id="GRV-00001",
                        complaint_text="Pothole on main road",
                        category_id="C001",
                        category="Roads and Infrastructure",
                        subcategory="Potholes",
                        department_id="D001",
                        broad_location_taluka="Nanded",
                        broad_location_locality="Main Road",
                        submission_date=date(2025, 7, 1),
                        status="Resolved",
                        priority="HIGH",
                        sla_days=5,
                        sensitive=False,
                        identity_hiding=False,
                        resolution_actor="HUMAN_OFFICER",
                        ai_auto_closed=False,
                    ),
                    Grievance(
                        grievance_id="GRV-00002",
                        complaint_text="Confidential safety concern",
                        category_id="C026",
                        category="Public Safety",
                        subcategory="Threat",
                        department_id="D016",
                        broad_location_taluka="Nanded",
                        broad_location_locality="Vazirabad",
                        submission_date=date(2025, 7, 2),
                        status="In Progress",
                        priority="CRITICAL",
                        sla_days=1,
                        sensitive=True,
                        identity_hiding=True,
                        resolution_actor="NOT_RESOLVED",
                        ai_auto_closed=False,
                    ),
                ]
            )
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_routes_registered_under_api_v1(self) -> None:
        paths = set(app.openapi()["paths"].keys())
        self.assertIn("/api/v1/health", paths)
        self.assertIn("/api/v1/categories", paths)
        self.assertIn("/api/v1/departments", paths)
        self.assertIn("/api/v1/grievances/history", paths)
        self.assertIn("/api/v1/metrics", paths)

    def test_health_and_reference_endpoints(self) -> None:
        with self.SessionFactory() as db:
            health = api_health(db=db)
            self.assertEqual(health.status, "ok")
            self.assertEqual(health.database, "connected")

            cats = list_categories(db=db)
            self.assertEqual(len(cats), 2)
            self.assertEqual([c.category_id for c in cats], ["C001", "C026"])

            depts = list_departments(db=db)
            self.assertEqual(len(depts), 2)
            self.assertEqual([d.department_id for d in depts], ["D001", "D016"])

    def test_history_pagination_and_filters(self) -> None:
        with self.SessionFactory() as db:
            page1 = list_historical_grievances(
                page=1, page_size=1, category_id=None, department_id=None, status=None, db=db
            )
            self.assertEqual(page1.total, 2)
            self.assertEqual(page1.total_pages, 2)
            self.assertEqual(len(page1.items), 1)
            self.assertEqual(page1.items[0].grievance_id, "GRV-00002")

            filtered = list_historical_grievances(
                page=1, page_size=20, category_id="C001", department_id="D001", status="resolved", db=db
            )
            self.assertEqual(filtered.total, 1)
            self.assertEqual(filtered.items[0].grievance_id, "GRV-00001")

    def test_metrics_endpoint(self) -> None:
        with self.SessionFactory() as db:
            metrics = get_metrics(db=db)
            self.assertEqual(metrics.total_departments, 2)
            self.assertEqual(metrics.total_categories, 2)
            self.assertEqual(metrics.total_historical_grievances, 2)
            self.assertEqual(metrics.sensitive_count, 1)
            self.assertEqual(metrics.non_sensitive_count, 1)
            self.assertEqual(metrics.by_department["D001"], 1)
            self.assertEqual(metrics.by_category["C026"], 1)

    def test_database_failure_returns_503(self) -> None:
        broken_db = MagicMock()
        broken_db.execute.side_effect = OperationalError("SELECT 1", {}, Exception("down"))
        with self.assertRaises(HTTPException) as ctx:
            api_health(db=broken_db)
        self.assertEqual(ctx.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
