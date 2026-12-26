"""Tests for Multilingual Voice-to-Text Integration (`POST /api/v1/intake/voice`)."""

from __future__ import annotations

import asyncio
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException, UploadFile
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.api.v1.voice import intake_voice_complaint  # noqa: E402
from app.models import Base, Department, GrievanceCategory  # noqa: E402
from app.schemas.intake import TextIntakeResponse  # noqa: E402
from app.services.policy_engine import DecisionStatus, PolicyAction, PolicyDecision  # noqa: E402
from app.services.stt_providers import STTProviderError, TranscriptionResult  # noqa: E402

VALID_WAV_BYTES = b"RIFF\x24\x00\x00\x00WAVEfmt "


class _FakeSTTProvider:
    def __init__(self, result: TranscriptionResult | None = None, error: Exception | None = None):
        self.name = "fake_sarvam"
        self.result = result
        self.error = error

    def transcribe(self, *, audio_bytes: bytes, filename: str, content_type: str | None = None):
        if self.error:
            raise self.error
        return self.result


def _make_upload(filename: str, data: bytes, content_type: str = "audio/wav") -> UploadFile:
    return UploadFile(filename=filename, file=io.BytesIO(data), headers={"content-type": content_type})


def _dummy_intake(text: str, lang: str) -> TextIntakeResponse:
    decision = PolicyDecision(
        permitted_action=PolicyAction.AUTO_ROUTE,
        decision_status=DecisionStatus.ALLOWED,
        reason_codes=["AUTO_ROUTE_POLICY_SATISFIED"],
        human_review_required=False,
        relevant_policy_rules=["RULE_AUTO_ROUTE_DOES_NOT_AUTHORIZE_RESOLVE"],
        category_id="C001",
        confidence=0.88,
    )
    return TextIntakeResponse(
        original_text=text,
        detected_language=lang,
        suggested_category_id="C001",
        classification_confidence=0.88,
        route_policy=decision,
        resolve_policy=decision,
        source="voice_transcript",
        auto_submitted=False,
    )


class TestVoiceIntake(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = create_engine("sqlite:///:memory:", future=True)
        Base.metadata.create_all(self.engine)
        self.SessionFactory = sessionmaker(bind=self.engine, class_=Session)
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
                    sla_days=5,
                    sensitive=False,
                    identity_hiding=False,
                    ai_auto_close_allowed=True,
                    human_review_required=False,
                )
            )
            db.commit()

    def tearDown(self) -> None:
        self.engine.dispose()

    def test_requires_consent(self) -> None:
        with self.SessionFactory() as db:
            with self.assertRaises(HTTPException) as ctx:
                asyncio.run(
                    intake_voice_complaint(
                        file=_make_upload("test.wav", VALID_WAV_BYTES),
                        consent_given=False,
                        draft_id=None,
                        db=db,
                    )
                )
            self.assertEqual(ctx.exception.status_code, 400)

    def test_rejects_empty_and_invalid_audio(self) -> None:
        with self.SessionFactory() as db:
            with self.assertRaises(HTTPException) as empty_ctx:
                asyncio.run(
                    intake_voice_complaint(
                        file=_make_upload("empty.wav", b""),
                        consent_given=True,
                        draft_id=None,
                        db=db,
                    )
                )
            self.assertEqual(empty_ctx.exception.status_code, 400)

            with self.assertRaises(HTTPException) as bad_ext:
                asyncio.run(
                    intake_voice_complaint(
                        file=_make_upload("malware.exe", b"MZ\x90\x00", "application/octet-stream"),
                        consent_given=True,
                        draft_id=None,
                        db=db,
                    )
                )
            self.assertEqual(bad_ext.exception.status_code, 415)

            with self.assertRaises(HTTPException) as bad_magic:
                asyncio.run(
                    intake_voice_complaint(
                        file=_make_upload("fake.wav", b"<html>not audio</html>"),
                        consent_given=True,
                        draft_id=None,
                        db=db,
                    )
                )
            self.assertEqual(bad_magic.exception.status_code, 400)

    def test_multilingual_voice_passes_to_intake_and_never_invents_confidence(self) -> None:
        cases = [
            ("mr", "मुखेड रोडवर मोठा खड्डा आहे"),
            ("hi", "सड़क पर बड़ा गड्ढा है"),
            ("en", "There is a pothole near the bus stand"),
            ("mixed", "Road war motha khadda ahe please fix"),
        ]
        with self.SessionFactory() as db:
            for lang, transcript in cases:
                fake_stt = _FakeSTTProvider(
                    TranscriptionResult(
                        transcription=transcript,
                        detected_language=lang,
                        provider="sarvam",
                        status="completed",
                        confidence=None,  # provider omitted confidence
                    )
                )
                with (
                    patch("app.api.v1.voice.get_stt_provider", return_value=fake_stt),
                    patch(
                        "app.api.v1.voice.process_text_intake",
                        return_value=_dummy_intake(transcript, lang),
                    ),
                ):
                    res = asyncio.run(
                        intake_voice_complaint(
                            file=_make_upload(f"{lang}.wav", VALID_WAV_BYTES),
                            consent_given=True,
                            draft_id=None,
                            db=db,
                        )
                    )
                self.assertEqual(res.transcription, transcript)
                self.assertEqual(res.detected_language, lang)
                self.assertIsNone(res.confidence)
                self.assertFalse(res.audio_retained)
                self.assertFalse(res.auto_submitted)

    def test_provider_failure_returns_502(self) -> None:
        with self.SessionFactory() as db:
            fake_stt = _FakeSTTProvider(error=STTProviderError("timeout"))
            with patch("app.api.v1.voice.get_stt_provider", return_value=fake_stt):
                with self.assertRaises(HTTPException) as ctx:
                    asyncio.run(
                        intake_voice_complaint(
                            file=_make_upload("test.wav", VALID_WAV_BYTES),
                            consent_given=True,
                            draft_id=None,
                            db=db,
                        )
                    )
            self.assertEqual(ctx.exception.status_code, 502)


if __name__ == "__main__":
    unittest.main()
