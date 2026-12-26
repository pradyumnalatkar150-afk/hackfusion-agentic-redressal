"""Automated tests for Task 3: Draft management, citizen confirmation & grievance APIs.

Uses an isolated in-memory SQLite database (compatible with both `unittest` and `pytest`).
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.v1.drafts import confirm_draft, create_draft, get_draft, update_draft  # noqa: E402
from app.api.v1.grievances import (  # noqa: E402
    get_grievance,
    get_grievance_status_history,
    list_grievances,
)
from app.models import (  # noqa: E402
    Base,
    Department,
    GrievanceCategory,
    GrievanceStatusHistory,
    Notification,
    OperationalAuditLog,
    OperationalGrievance,
)
from app.schemas.operational import (  # noqa: E402
    DraftCreateRequest,
    DraftUpdateRequest,
    OperationalGrievanceResponse,
)


class TestGrievanceWorkflow(unittest.TestCase):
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
                        department_id="D017",
                        department_name="District Women Support Cell",
                        service_scope="Women safety",
                        jurisdiction_type="District-wide",
                        jurisdiction_mapping="Nanded",
                        contact_email_demo="demo-womensupport@example.invalid",
                        contact_channel="Mock email",
                        mock_webhook_id="MOCK-WEBHOOK-D017",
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

    def test_draft_lifecycle_and_idempotent_confirmation(self) -> None:
        with self.SessionFactory() as db:
            # 1. Create incomplete draft
            draft = create_draft(
                DraftCreateRequest(complaint_text="Broken road near bus stand", category_id="C001"),
                db=db,
            )
            self.assertFalse(draft.is_submitted)
            self.assertEqual(draft.department_id, "D001")

            # Draft must not appear in submitted grievances
            empty_page = list_grievances(
                page=1,
                page_size=20,
                status_filter=None,
                category_id=None,
                department_id=None,
                date_from=None,
                date_to=None,
                db=db,
            )
            self.assertEqual(empty_page.total, 0)

            # 2. Retrieve & update draft
            fetched = get_draft(draft.id, db=db)
            self.assertEqual(fetched.id, draft.id)

            updated = update_draft(
                draft.id,
                DraftUpdateRequest(
                    broad_location_taluka="Nanded",
                    broad_location_locality="Shivaji Nagar",
                ),
                db=db,
            )
            self.assertEqual(updated.broad_location_taluka, "Nanded")

            # 3. Confirm draft -> creates grievance, status history, and audit log
            confirmed = confirm_draft(draft.id, db=db)
            self.assertEqual(confirmed.status, "SUBMITTED")
            self.assertTrue(confirmed.reference_number.startswith("HF-"))
            self.assertFalse(confirmed.idempotent_replay)

            # 4. Repeat confirmation -> returns SAME grievance without duplicate
            replayed = confirm_draft(draft.id, db=db)
            self.assertTrue(replayed.idempotent_replay)
            self.assertEqual(replayed.grievance_id, confirmed.grievance_id)
            self.assertEqual(replayed.reference_number, confirmed.reference_number)

            self.assertEqual(
                db.scalar(select(func.count()).select_from(OperationalGrievance)), 1
            )
            self.assertEqual(
                db.scalar(select(func.count()).select_from(GrievanceStatusHistory)), 1
            )
            self.assertEqual(
                db.scalar(select(func.count()).select_from(OperationalAuditLog)), 1
            )
            # Zero real/simulated notifications dispatched during submission
            self.assertEqual(db.scalar(select(func.count()).select_from(Notification)), 0)

            # 5. Submitted draft cannot be edited
            with self.assertRaises(HTTPException) as ctx:
                update_draft(draft.id, DraftUpdateRequest(complaint_text="Edit attempt"), db=db)
            self.assertEqual(ctx.exception.status_code, 409)

            # 6. Retrieve grievance and status history
            grievance = get_grievance(confirmed.grievance_id, db=db)
            resp = OperationalGrievanceResponse.model_validate(grievance)
            self.assertNotIn("reviewer_notes", resp.model_dump())

            history = get_grievance_status_history(confirmed.grievance_id, db=db)
            self.assertEqual(len(history), 1)
            self.assertIsNone(history[0].from_status)
            self.assertEqual(history[0].to_status, "SUBMITTED")

    def test_sensitive_flags_always_come_from_category_master(self) -> None:
        with self.SessionFactory() as db:
            draft = create_draft(
                DraftCreateRequest(
                    complaint_text="Confidential women safety report",
                    category_id="C017",
                    broad_location_taluka="Nanded",
                    broad_location_locality="Taroda",
                ),
                db=db,
            )
            confirmed = confirm_draft(draft.id, db=db)
            grievance = db.get(OperationalGrievance, confirmed.grievance_id)
            self.assertIsNotNone(grievance)
            self.assertTrue(grievance.sensitive)
            self.assertTrue(grievance.identity_hiding)
            self.assertTrue(grievance.human_review_required)
            self.assertFalse(grievance.ai_auto_close_allowed)

    def test_invalid_category_and_missing_required_fields(self) -> None:
        with self.SessionFactory() as db:
            with self.assertRaises(HTTPException) as bad_cat:
                create_draft(DraftCreateRequest(category_id="INVALID"), db=db)
            self.assertEqual(bad_cat.exception.status_code, 400)

            incomplete = create_draft(DraftCreateRequest(category_id="C001"), db=db)
            with self.assertRaises(HTTPException) as missing:
                confirm_draft(incomplete.id, db=db)
            self.assertEqual(missing.exception.status_code, 422)

            with self.assertRaises(HTTPException) as not_found:
                get_draft(uuid4(), db=db)
            self.assertEqual(not_found.exception.status_code, 404)

    def test_confirmation_rolls_back_on_commit_failure(self) -> None:
        with self.SessionFactory() as db:
            draft = create_draft(
                DraftCreateRequest(
                    complaint_text="Drain blocked",
                    category_id="C001",
                    broad_location_taluka="Nanded",
                    broad_location_locality="CIDCO",
                ),
                db=db,
            )
            with patch.object(
                db,
                "commit",
                side_effect=OperationalError("COMMIT", {}, Exception("simulated failure")),
            ):
                with self.assertRaises(HTTPException) as ctx:
                    confirm_draft(draft.id, db=db)
                self.assertEqual(ctx.exception.status_code, 503)

            self.assertEqual(
                db.scalar(select(func.count()).select_from(OperationalGrievance)), 0
            )
            self.assertFalse(db.get(draft.__class__, draft.id).is_submitted)


if __name__ == "__main__":
    unittest.main()
