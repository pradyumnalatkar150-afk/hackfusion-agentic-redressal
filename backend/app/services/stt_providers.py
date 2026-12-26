"""Replaceable Speech-to-Text provider interface for Marathi, Hindi, and English.

Primary recommendation: Sarvam AI (`saarika:v2.5`) for superior Marathi/Hindi/code-mixed accuracy.
Fallback option: OpenAI Whisper (`whisper-1`).

Never invents a confidence score when the provider does not genuinely supply one.
"""

from __future__ import annotations

import json
import mimetypes
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from typing import Protocol

from app.core.config import settings


class STTProviderError(RuntimeError):
    """Raised on STT timeouts, HTTP failures, or invalid provider responses."""


@dataclass
class TranscriptionResult:
    transcription: str
    detected_language: str | None
    provider: str
    status: str  # "completed" | "empty" | "unclear"
    confidence: float | None = None  # Only populated if genuinely returned by provider


class SpeechToTextProvider(Protocol):
    name: str

    def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str,
        content_type: str | None = None,
    ) -> TranscriptionResult: ...


def _encode_multipart(
    *,
    fields: dict[str, str],
    file_field: str,
    filename: str,
    file_bytes: bytes,
    content_type: str,
) -> tuple[bytes, str]:
    boundary = f"----HackFusion{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for key, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode("utf-8"))
        chunks.append(f"{value}\r\n".encode("utf-8"))
    chunks.append(f"--{boundary}\r\n".encode("utf-8"))
    chunks.append(
        f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'.encode("utf-8")
    )
    chunks.append(f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"))
    chunks.append(file_bytes)
    chunks.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


class SarvamSTTProvider:
    """Primary STT provider optimized for Marathi, Hindi, English, and code-mixed Indian speech."""

    name = "sarvam"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else settings.SARVAM_API_KEY
        self.model = model or settings.SARVAM_STT_MODEL
        self.timeout_seconds = timeout_seconds or settings.STT_TIMEOUT_SECONDS

    def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str,
        content_type: str | None = None,
    ) -> TranscriptionResult:
        if not self.api_key:
            raise STTProviderError("SARVAM_API_KEY is not configured.")

        mime = content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        body, header_ct = _encode_multipart(
            fields={"model": self.model, "language_code": "unknown"},
            file_field="file",
            filename=filename,
            file_bytes=audio_bytes,
            content_type=mime,
        )
        req = urllib.request.Request(
            "https://api.sarvam.ai/speech-to-text",
            data=body,
            headers={
                "api-subscription-key": self.api_key,
                "Content-Type": header_ct,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise STTProviderError(f"Sarvam STT HTTP error: {exc.code}.") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise STTProviderError("Sarvam STT request failed or timed out.") from exc

        transcript = (data.get("transcript") or "").strip()
        language = data.get("language_code")
        # Never invent confidence if the provider does not include one
        raw_conf = data.get("confidence")
        confidence = float(raw_conf) if isinstance(raw_conf, (int, float)) else None

        return TranscriptionResult(
            transcription=transcript,
            detected_language=language,
            provider=self.name,
            status="completed" if transcript else "empty",
            confidence=confidence,
        )


class WhisperSTTProvider:
    """Fallback STT provider via OpenAI Whisper API."""

    name = "whisper"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else settings.OPENAI_API_KEY
        self.model = model or settings.WHISPER_MODEL
        self.timeout_seconds = timeout_seconds or settings.STT_TIMEOUT_SECONDS

    def transcribe(
        self,
        *,
        audio_bytes: bytes,
        filename: str,
        content_type: str | None = None,
    ) -> TranscriptionResult:
        if not self.api_key:
            raise STTProviderError("OPENAI_API_KEY is not configured.")

        mime = content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        body, header_ct = _encode_multipart(
            fields={"model": self.model, "response_format": "verbose_json"},
            file_field="file",
            filename=filename,
            file_bytes=audio_bytes,
            content_type=mime,
        )
        req = urllib.request.Request(
            "https://api.openai.com/v1/audio/transcriptions",
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": header_ct,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise STTProviderError(f"Whisper STT HTTP error: {exc.code}.") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise STTProviderError("Whisper STT request failed or timed out.") from exc

        transcript = (data.get("text") or "").strip()
        language = data.get("language")
        # Whisper verbose_json does not guarantee a calibrated confidence score
        return TranscriptionResult(
            transcription=transcript,
            detected_language=language,
            provider=self.name,
            status="completed" if transcript else "empty",
            confidence=None,
        )


def get_stt_provider(provider_name: str | None = None) -> SpeechToTextProvider:
    choice = (provider_name or settings.STT_PROVIDER).strip().lower()
    if choice == "sarvam":
        return SarvamSTTProvider()
    if choice == "whisper":
        return WhisperSTTProvider()
    raise STTProviderError(f"Unsupported STT_PROVIDER: {choice!r}")
