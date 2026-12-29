"""Multilingual Voice-to-Text upload endpoint (`POST /api/v1/intake/voice`).

- Requires explicit citizen consent before audio processing.
- Validates extension, MIME type, size, empty payloads, and magic bytes.
- Never retains raw audio when VOICE_RETAIN_RAW_AUDIO=false.
- Passes the transcript directly into Task 2 `process_text_intake` (no duplication).
- Never auto-submits a grievance; citizen confirmation remains mandatory.
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.connection import get_db
from app.schemas.voice import VoiceIntakeResponse
from app.services.intake_service import IntakeProviderError, process_text_intake
from app.services.stt_providers import STTProviderError, get_stt_provider

router = APIRouter(prefix="/intake", tags=["Multilingual Intake"])

ALLOWED_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".webm"}
ALLOWED_CONTENT_TYPES = {
    "audio/wav",
    "audio/x-wav",
    "audio/wave",
    "audio/mpeg",
    "audio/mp3",
    "audio/mp4",
    "audio/x-m4a",
    "audio/ogg",
    "audio/webm",
    "application/octet-stream",
}


def _has_valid_audio_magic(data: bytes) -> bool:
    """Basic header check to reject disguised scripts/executables/HTML."""
    if len(data) < 4:
        return False
    if data[:4] == b"RIFF":  # WAV
        return True
    if data[:3] == b"ID3" or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):  # MP3
        return True
    if data[:4] == b"OggS":  # OGG
        return True
    if data[:4] == b"\x1a\x45\xdf\xa3":  # WebM/Matroska
        return True
    if len(data) >= 8 and data[4:8] == b"ftyp":  # M4A/MP4
        return True
    return False


@router.post("/voice", response_model=VoiceIntakeResponse)
async def intake_voice_complaint(
    file: UploadFile = File(...),
    consent_given: bool = Form(...),
    draft_id: UUID | None = Form(default=None),
    db: Session = Depends(get_db),
) -> VoiceIntakeResponse:
    if not consent_given:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit audio processing consent is required.",
        )

    filename = Path(file.filename or "audio.wav").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported audio format {ext!r}. Allowed: {sorted(ALLOWED_EXTENSIONS)}.",
        )

    raw_ct = (file.content_type or "").split(";", 1)[0].strip().lower()
    if raw_ct and raw_ct not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported content type {file.content_type!r}.",
        )

    audio_bytes = await file.read(settings.VOICE_MAX_FILE_BYTES + 1)
    if len(audio_bytes) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded audio file is empty.",
        )
    if len(audio_bytes) > settings.VOICE_MAX_FILE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Audio file exceeds maximum size of {settings.VOICE_MAX_FILE_BYTES} bytes.",
        )
    if not _has_valid_audio_magic(audio_bytes):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or unrecognized audio file content.",
        )

    try:
        stt_provider = get_stt_provider()
        stt_result = stt_provider.transcribe(
            audio_bytes=audio_bytes,
            filename=filename,
            content_type=file.content_type,
        )
    except STTProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        # Clear in-memory reference when raw audio retention is disabled
        if not settings.VOICE_RETAIN_RAW_AUDIO:
            del audio_bytes

    if not stt_result.transcription:
        return VoiceIntakeResponse(
            transcription="",
            detected_language=stt_result.detected_language,
            transcription_provider=stt_result.provider,
            transcription_status="empty",
            confidence=stt_result.confidence,
            audio_retained=settings.VOICE_RETAIN_RAW_AUDIO,
            intake=None,
            auto_submitted=False,
        )

    try:
        intake_result = process_text_intake(
            db,
            original_text=stt_result.transcription,
            source="voice_transcript",
            draft_id=draft_id,
        )
    except IntakeProviderError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Database error during voice intake.") from exc

    return VoiceIntakeResponse(
        transcription=stt_result.transcription,
        detected_language=stt_result.detected_language or intake_result.detected_language,
        transcription_provider=stt_result.provider,
        transcription_status=stt_result.status,
        confidence=stt_result.confidence,
        audio_retained=settings.VOICE_RETAIN_RAW_AUDIO,
        intake=intake_result,
        auto_submitted=False,
    )
