"""Automated tests for the CSV import and validation pipeline.

Compatible with both `pytest` and `python -m unittest`.
Uses an isolated in-memory SQLite database so production/dev PostgreSQL data
is never touched, and never sends emails or triggers webhooks.
"""

from __future__ import annotations

import csv
import sys
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.models import Base, Department, Grievance, GrievanceCategory, NotificationLog  # noqa: E402
from scripts.validate_datasets import run_import_pipeline  # noqa: E402


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _sample_fixtures(data_dir: Path) -> None:
    _write_csv(
        data_dir / "department_directory.csv",
        [
            "department_id",
            "department_name",
            "service_scope",
            "jurisdiction_type",
            "jurisdiction_mapping",
            "contact_email_demo",
            "contact_channel",
            "mock_webhook_id",
            "is_real_contact",
            "notes",
        ],
        [
            {
                "department_id": "D001",
                "department_name": "Public Works Department",
                "service_scope": "Roads",
                "jurisdiction_type": "District-wide",
                "jurisdiction_mapping": "Nanded",
                "contact_email_demo": "demo-pwd@example.invalid",
                "contact_channel": "Mock email + mock webhook",
                "mock_webhook_id": "MOCK-WEBHOOK-D001",
                "is_real_contact": "False",
                "notes": "Synthetic demo entry.",
            },
            {
                "department_id": "D016",
                "department_name": "Police / Public Safety Liaison",
                "service_scope": "Public safety",
                "jurisdiction_type": "District-wide",
                "jurisdiction_mapping": "Nanded",
                "contact_email_demo": "demo-safety@example.invalid",
                "contact_channel": "Mock email + mock webhook",
                "mock_webhook_id": "MOCK-WEBHOOK-D016",
                "is_real_contact": "False",
                "notes": "Synthetic demo entry.",
            },
        ],
    )
    _write_csv(
        data_dir / "grievance_category_master.csv",
        [
            "category_id",
            "category",
            "subcategory",
            "department_id",
            "default_priority",
            "sla_days",
            "sensitive",
            "identity_hiding",
            "ai_auto_close_allowed",
            "human_review_required",
            "data_origin",
        ],
        [
            {
                "category_id": "C001",
                "category": "Roads and Infrastructure",
                "subcategory": "Potholes / damaged roads",
                "department_id": "D001",
                "default_priority": "HIGH",
                "sla_days": "5",
                "sensitive": "False",
                "identity_hiding": "False",
                "ai_auto_close_allowed": "True",
                "human_review_required": "False",
                "data_origin": "SYNTHETIC_DEMO",
            },
            {
                "category_id": "C026",
                "category": "Public Safety",
                "subcategory": "Threat / immediate public safety concern",
                "department_id": "D016",
                "default_priority": "CRITICAL",
                "sla_days": "1",
                "sensitive": "True",
                "identity_hiding": "True",
                "ai_auto_close_allowed": "False",
                "human_review_required": "True",
                "data_origin": "SYNTHETIC_DEMO",
            },
        ],
    )
    _write_csv(
        data_dir / "mock_grievance_history.csv",
        [
            "grievance_id",
            "complaint_text",
            "category_id",
            "category",
            "subcategory",
            "department_id",
            "broad_location_taluka",
            "broad_location_locality",
            "submission_date",
            "resolution_date",
            "status",
            "resolution_text",
            "citizen_feedback",
            "priority",
            "sla_days",
            "sensitive",
            "identity_hiding",
            "resolution_actor",
            "ai_auto_closed",
            "data_origin",
        ],
        [
            {
                "grievance_id": "GRV-00001",
                "complaint_text": "Pothole near main square.",
                "category_id": "C001",
                "category": "Roads and Infrastructure",
                "subcategory": "Potholes / damaged roads",
                "department_id": "D001",
                "broad_location_taluka": "Nanded",
                "broad_location_locality": "Main Square",
                "submission_date": "2025-07-01",
                "resolution_date": "2025-07-03",
                "status": "Resolved",
                "resolution_text": "Inspection scheduled.",
                "citizen_feedback": "Satisfied",
                "priority": "HIGH",
                "sla_days": "5",
                "sensitive": "False",
                "identity_hiding": "False",
                "resolution_actor": "HUMAN_OFFICER",
                "ai_auto_closed": "False",
                "data_origin": "SYNTHETIC_DEMO",
            },
            {
                "grievance_id": "GRV-00002",
                "complaint_text": "Confidential safety concern.",
                "category_id": "C026",
                "category": "Public Safety",
                "subcategory": "Threat / immediate public safety concern",
                "department_id": "D016",
                "broad_location_taluka": "Nanded",
                "broad_location_locality": "Vazirabad",
                "submission_date": "2025-07-02",
                "resolution_date": "",
                "status": "In Progress",
                "resolution_text": "",
                "citizen_feedback": "Not yet provided",
                "priority": "CRITICAL",
                "sla_days": "1",
                "sensitive": "True",
                "identity_hiding": "True",
                "resolution_actor": "NOT_RESOLVED",
                "ai_auto_closed": "False",
                "data_origin": "SYNTHETIC_DEMO",
            },
        ],
    )


class TestImportPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionFactory = sessionmaker(bind=self.engine, class_=Session)
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name)
        _sample_fixtures(self.data_dir)

    def tearDown(self) -> None:
        self.tmp.cleanup()
        self.engine.dispose()

    def test_import_and_idempotent_rerun_no_side_effects(self) -> None:
        with self.SessionFactory() as session:
            first = run_import_pipeline(
                session,
                self.data_dir,
                expected_departments=2,
                expected_categories=2,
                expected_grievances=2,
            )
            self.assertEqual(first["status"], "success")
            self.assertEqual(first["steps"]["departments"]["inserted"], 2)
            self.assertEqual(first["steps"]["categories"]["inserted"], 2)
            self.assertEqual(first["steps"]["grievances"]["inserted"], 2)

        with self.SessionFactory() as session:
            second = run_import_pipeline(
                session,
                self.data_dir,
                expected_departments=2,
                expected_categories=2,
                expected_grievances=2,
            )
            self.assertEqual(second["status"], "success")
            self.assertEqual(second["steps"]["departments"]["inserted"], 0)
            self.assertEqual(second["steps"]["departments"]["updated"], 2)
            self.assertEqual(second["steps"]["grievances"]["inserted"], 0)
            self.assertEqual(second["steps"]["grievances"]["updated"], 2)

            self.assertEqual(session.scalar(select(func.count()).select_from(Department)), 2)
            self.assertEqual(
                session.scalar(select(func.count()).select_from(GrievanceCategory)), 2
            )
            self.assertEqual(session.scalar(select(func.count()).select_from(Grievance)), 2)
            # Zero mock emails or webhooks recorded/dispatched during import
            self.assertEqual(
                session.scalar(select(func.count()).select_from(NotificationLog)), 0
            )

    def test_validation_rolls_back_on_wrong_expected_count(self) -> None:
        with self.SessionFactory() as session:
            report = run_import_pipeline(
                session,
                self.data_dir,
                expected_departments=20,
                expected_categories=30,
                expected_grievances=800,
            )
            self.assertEqual(report["status"], "rolled_back")
            self.assertFalse(report["validation"]["valid"])
            self.assertEqual(session.scalar(select(func.count()).select_from(Department)), 0)
            self.assertEqual(session.scalar(select(func.count()).select_from(Grievance)), 0)

    def test_validation_rejects_sensitive_ai_auto_closed(self) -> None:
        hist_path = self.data_dir / "mock_grievance_history.csv"
        text = hist_path.read_text(encoding="utf-8")
        hist_path.write_text(
            text.replace("True,True,NOT_RESOLVED,False", "True,True,AI_SYSTEM_DEMO,True"),
            encoding="utf-8",
        )
        with self.SessionFactory() as session:
            report = run_import_pipeline(
                session,
                self.data_dir,
                expected_departments=2,
                expected_categories=2,
                expected_grievances=2,
            )
            self.assertEqual(report["status"], "rolled_back")
            self.assertTrue(
                any("must never be AI auto-closed" in e for e in report["validation"]["errors"])
            )

    def test_validation_rejects_duplicate_department_id(self) -> None:
        dept_path = self.data_dir / "department_directory.csv"
        lines = dept_path.read_text(encoding="utf-8").splitlines()
        lines.append(lines[1])  # duplicate D001
        dept_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        with self.SessionFactory() as session:
            report = run_import_pipeline(
                session,
                self.data_dir,
                expected_departments=2,
                expected_categories=2,
                expected_grievances=2,
            )
            self.assertEqual(report["status"], "rolled_back")
            self.assertIn("duplicate department_id", report["error"])

    def test_official_headers_and_optional_non_official_fields(self) -> None:
        # Rewrite departments without is_real_contact/notes
        _write_csv(
            self.data_dir / "department_directory.csv",
            [
                "department_id",
                "department_name",
                "service_scope",
                "jurisdiction_type",
                "jurisdiction_mapping",
                "contact_email_demo",
                "contact_channel",
                "mock_webhook_id",
            ],
            [
                {
                    "department_id": "D001",
                    "department_name": "Public Works Department",
                    "service_scope": "Roads",
                    "jurisdiction_type": "District-wide",
                    "jurisdiction_mapping": "Nanded",
                    "contact_email_demo": "demo-pwd@example.invalid",
                    "contact_channel": "Mock email + mock webhook",
                    "mock_webhook_id": "MOCK-WEBHOOK-D001",
                },
            ],
        )
        # Rewrite categories using official Dataset Guide headers
        _write_csv(
            self.data_dir / "grievance_category_master.csv",
            [
                "category_id",
                "category",
                "subcategory",
                "responsible_department_id",
                "default_assignee",
                "sla_days",
                "sensitive",
                "identity_hiding",
                "default_priority",
                "auto_resolution_allowed",
            ],
            [
                {
                    "category_id": "C001",
                    "category": "Roads and Infrastructure",
                    "subcategory": "Potholes / damaged roads",
                    "responsible_department_id": "D001",
                    "default_assignee": "PWD Junior Engineer",
                    "sla_days": "5",
                    "sensitive": "False",
                    "identity_hiding": "False",
                    "default_priority": "HIGH",
                    "auto_resolution_allowed": "True",
                },
            ],
        )
        # Rewrite history without data_origin
        _write_csv(
            self.data_dir / "mock_grievance_history.csv",
            [
                "grievance_id",
                "complaint_text",
                "category_id",
                "category",
                "subcategory",
                "department_id",
                "broad_location_taluka",
                "broad_location_locality",
                "submission_date",
                "resolution_date",
                "status",
                "resolution_text",
                "citizen_feedback",
                "priority",
                "sla_days",
                "sensitive",
                "identity_hiding",
                "resolution_actor",
                "ai_auto_closed",
            ],
            [
                {
                    "grievance_id": "GRV-00001",
                    "complaint_text": "Pothole near main square.",
                    "category_id": "C001",
                    "category": "Roads and Infrastructure",
                    "subcategory": "Potholes / damaged roads",
                    "department_id": "D001",
                    "broad_location_taluka": "Nanded",
                    "broad_location_locality": "Main Square",
                    "submission_date": "2025-07-01",
                    "resolution_date": "2025-07-03",
                    "status": "Resolved",
                    "resolution_text": "Patched.",
                    "citizen_feedback": "Satisfied",
                    "priority": "HIGH",
                    "sla_days": "5",
                    "sensitive": "False",
                    "identity_hiding": "False",
                    "resolution_actor": "HUMAN_OFFICER",
                    "ai_auto_closed": "False",
                },
            ],
        )

        with self.SessionFactory() as session:
            report = run_import_pipeline(
                session,
                self.data_dir,
                expected_departments=1,
                expected_categories=1,
                expected_grievances=1,
            )
            self.assertEqual(report["status"], "success")
            cat = session.get(GrievanceCategory, "C001")
            self.assertIsNotNone(cat)
            self.assertEqual(cat.responsible_department_id, "D001")
            self.assertEqual(cat.default_assignee, "PWD Junior Engineer")
            self.assertTrue(cat.auto_resolution_allowed)
            dept = session.get(Department, "D001")
            self.assertIsNone(dept.is_real_contact)
            griev = session.get(Grievance, "GRV-00001")
            self.assertIsNone(griev.data_origin)

    def test_rejects_missing_safety_flag_instead_of_defaulting_false(self) -> None:
        cat_path = self.data_dir / "grievance_category_master.csv"
        text = cat_path.read_text(encoding="utf-8")
        cat_path.write_text(
            text.replace("False,False,True,False", ",False,True,False"),
            encoding="utf-8",
        )
        with self.SessionFactory() as session:
            report = run_import_pipeline(
                session,
                self.data_dir,
                expected_departments=2,
                expected_categories=2,
                expected_grievances=2,
            )
            self.assertEqual(report["status"], "rolled_back")
            self.assertIn("missing required safety/policy boolean field 'sensitive'", report["error"])

    def test_rejects_sensitive_category_with_auto_resolution_allowed(self) -> None:
        cat_path = self.data_dir / "grievance_category_master.csv"
        text = cat_path.read_text(encoding="utf-8")
        cat_path.write_text(
            text.replace("True,True,False,True", "True,True,True,True"),
            encoding="utf-8",
        )
        with self.SessionFactory() as session:
            report = run_import_pipeline(
                session,
                self.data_dir,
                expected_departments=2,
                expected_categories=2,
                expected_grievances=2,
            )
            self.assertEqual(report["status"], "rolled_back")
            self.assertTrue(
                any(
                    "Sensitive/identity-hiding categories cannot allow auto-resolution" in e
                    for e in report["validation"]["errors"]
                )
            )

    def test_dry_run_validates_without_committing(self) -> None:
        with self.SessionFactory() as session:
            report = run_import_pipeline(
                session,
                self.data_dir,
                expected_departments=2,
                expected_categories=2,
                expected_grievances=2,
                dry_run=True,
            )
            self.assertEqual(report["status"], "dry_run_success")
            self.assertTrue(report["dry_run"])
            self.assertTrue(report["validation"]["valid"])
            self.assertEqual(session.scalar(select(func.count()).select_from(Department)), 0)
            self.assertEqual(session.scalar(select(func.count()).select_from(Grievance)), 0)


if __name__ == "__main__":
    unittest.main()
