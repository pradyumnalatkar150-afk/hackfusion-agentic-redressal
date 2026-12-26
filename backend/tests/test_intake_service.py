"""Tests for Multilingual AI Grievance Intake (Marathi, Hindi, English, mixed)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.models import Base, Department, GrievanceCategory, GrievanceDraft  # noqa: E402
from app.services.intake_service import IntakeProviderError, process_text_intake  # noqa: E402
from app.services.pii_redaction import redact_pii  # noqa: E402
from app.services.policy_engine import DecisionStatus  # noqa: E402


class _FakeProvider:
    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.last_redacted_text: str | None = None

    def extract(self, *, redacted_text: str, categories: list[dict[str, str]]) -> dict:
        self.last_redacted_text = redacted_text
        return self.payload


class TestMultilingualIntake(unittest.TestCase):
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
                        department_id="D002",
                        department_name="Water Supply Department",
                        service_scope="Water",
                        jurisdiction_type="District-wide",
                        jurisdiction_mapping="Nanded",
                        contact_email_demo="demo-water@example.invalid",
                        contact_channel="Mock",
                        mock_webhook_id="MOCK-D002",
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

    def test_pii_redaction_before_llm_call(self) -> None:
        text = "Call me on 9876543210 or test@example.com Aadhaar 1234 5678 9012"
        redacted, found = redact_pii(text)
        self.assertNotIn("9876543210", redacted)
        self.assertNotIn("test@example.com", redacted)
        self.assertNotIn("1234 5678 9012", redacted)
        self.assertIn("PHONE", found)
        self.assertIn("EMAIL", found)
        self.assertIn("AADHAAR", found)

    def test_marathi_hindi_english_and_mixed_intake(self) -> None:
        cases = [
            ("mr", "मुखेड रोडवर मोठा खड्डा आहे", "C001", 0.92),
            ("hi", "हमारे इलाके में पानी की पाइप लीक हो रही है", "C003", 0.88),
            ("en", "Large pothole near Bus Stand Nanded", "C001", 0.95),
            ("mixed", "Vazirabad near water pipe leak zala ahe plzz fix", "C003", 0.82),
        ]
        with self.SessionFactory() as db:
            for lang, text, cat_id, conf in cases:
                provider = _FakeProvider(
                    {
                        "original_text": text,
                        "detected_language": lang,
                        "normalized_description": f"Normalized {lang}",
                        "suggested_category_id": cat_id,
                        "suggested_location": "Nanded",
                        "suggested_urgency": "HIGH",
                        "missing_information": [],
                        "clarification_questions": [],
                        "classification_confidence": conf,
                    }
                )
                result = process_text_intake(db, original_text=text, provider=provider)
                self.assertEqual(result.original_text, text)
                self.assertEqual(result.detected_language, lang)
                self.assertEqual(result.suggested_category_id, cat_id)
                self.assertFalse(result.auto_submitted)

    def test_llm_cannot_override_sensitive_flags_or_invent_category(self) -> None:
        with self.SessionFactory() as db:
            # LLM tries to set sensitive=False on C017 -> must be ignored!
            provider_sens = _FakeProvider(
                {
                    "detected_language": "mr",
                    "normalized_description": "Confidential women safety report",
                    "suggested_category_id": "C017",
                    "sensitive": False,
                    "identity_hiding": False,
                    "classification_confidence": 0.99,
                }
            )
            res = process_text_intake(
                db,
                original_text="गोपनीय महिला सुरक्षा तक्रार 9876543210",
                provider=provider_sens,
            )
            self.assertNotIn("9876543210", provider_sens.last_redacted_text or "")
            self.assertTrue(res.sensitive)
            self.assertTrue(res.identity_hiding)
            self.assertTrue(res.human_review_required)
            self.assertEqual(res.resolve_policy.decision_status, DecisionStatus.DENIED)

            # Hallucinated category ID must be rejected
            provider_bad = _FakeProvider(
                {
                    "detected_language": "en",
                    "suggested_category_id": "C999_FAKE",
                    "classification_confidence": 0.99,
                }
            )
            res_bad = process_text_intake(
                db, original_text="Unknown issue", provider=provider_bad
            )
            self.assertIsNone(res_bad.suggested_category_id)
            self.assertIn("valid_category_id", res_bad.missing_information)
            self.assertEqual(res_bad.route_policy.decision_status, DecisionStatus.DENIED)

    def test_draft_population_preserves_original_and_never_auto_submits(self) -> None:
        with self.SessionFactory() as db:
            draft = GrievanceDraft(is_submitted=False)
            db.add(draft)
            db.commit()
            db.refresh(draft)

            provider = _FakeProvider(
                {
                    "detected_language": "hi",
                    "normalized_description": "Road pothole",
                    "suggested_category_id": "C001",
                    "suggested_location": "Shivaji Nagar",
                    "classification_confidence": 0.91,
                }
            )
            res = process_text_intake(
                db,
                original_text="शिवजी नगर में गड्ढा है",
                draft_id=draft.id,
                provider=provider,
            )
            db.refresh(draft)
            self.assertEqual(res.draft_id, draft.id)
            self.assertFalse(draft.is_submitted)
            self.assertEqual(draft.complaint_text, "शिवजी नगर में गड्ढा है")
            self.assertEqual(draft.category_id, "C001")
            self.assertEqual(draft.department_id, "D001")

    def test_malformed_provider_response_raises_clean_error(self) -> None:
        class _BadProvider:
            def extract(self, *, redacted_text: str, categories: list[dict[str, str]]) -> dict:
                return {"classification_confidence": "not-a-float"}

        with self.SessionFactory() as db:
            with self.assertRaises(IntakeProviderError):
                process_text_intake(db, original_text="Test", provider=_BadProvider())


if __name__ == "__main__":
    unittest.main()
