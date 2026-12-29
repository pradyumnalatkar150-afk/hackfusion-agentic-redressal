"""Sanitized Observability Service for GrievAI (Langfuse + local trace viewer).

Privacy & security guarantees:
- Centralized PII & secret redaction runs BEFORE any external trace export.
- Never sends raw complaint descriptions, names, phones, emails, Aadhaar/PAN,
  audio bytes, API keys, DB credentials, tokens, or private reviewer_notes.
- Never records private chain-of-thought.
- If Langfuse is unconfigured or unavailable, core grievance workflows continue
  without error, and sanitized traces remain inspectable via the local viewer.
"""

from __future__ import annotations

import logging
import os
import re
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.core.config import settings
from app.services.pii_redaction import redact_pii

logger = logging.getLogger("grievai.observability")

_SENSITIVE_KEYS = {
    "complaint_text",
    "original_text",
    "raw_text",
    "audio",
    "audio_bytes",
    "reviewer_notes",
    "password",
    "secret",
    "api_key",
    "token",
    "authorization",
    "database_url",
    "contact_email",
    "email",
    "phone",
    "mobile",
    "address",
    "citizen_name",
    "name",
}

_SECRET_PATTERN = re.compile(
    r"(?:AIza[0-9A-Za-z\-_]{20,}|sk-[A-Za-z0-9\-_]{16,}|pk-lf-[A-Za-z0-9\-_]+|sk-lf-[A-Za-z0-9\-_]+|postgresql\+\w+://\S+)",
    re.IGNORECASE,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def redact_trace_payload(value: Any) -> Any:
    """Recursively redact sensitive keys, PII, and secret patterns before tracing."""
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_lower = str(k).lower()
            if any(sk in key_lower for sk in _SENSITIVE_KEYS):
                sanitized[k] = "[REDACTED]"
            else:
                sanitized[k] = redact_trace_payload(v)
        return sanitized
    if isinstance(value, list):
        return [redact_trace_payload(item) for item in value]
    if isinstance(value, bytes):
        return "[REDACTED_BINARY]"
    if isinstance(value, str):
        redacted, _ = redact_pii(value)
        return _SECRET_PATTERN.sub("[REDACTED_SECRET]", redacted)
    return value


@dataclass
class TraceSpan:
    span_id: str
    parent_trace_id: str
    stage_name: str
    status: str = "OK"
    started_at: str = field(default_factory=_utc_now)
    ended_at: str | None = None
    duration_ms: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@dataclass
class WorkflowTrace:
    trace_id: str
    run_id: str
    name: str
    status: str = "RUNNING"
    started_at: str = field(default_factory=_utc_now)
    ended_at: str | None = None
    exported_to_langfuse: bool = False
    spans: list[TraceSpan] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "run_id": self.run_id,
            "name": self.name,
            "status": self.status,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "exported_to_langfuse": self.exported_to_langfuse,
            "metadata": redact_trace_payload(self.metadata),
            "spans": [
                {
                    "span_id": s.span_id,
                    "parent_trace_id": s.parent_trace_id,
                    "stage_name": s.stage_name,
                    "status": s.status,
                    "started_at": s.started_at,
                    "ended_at": s.ended_at,
                    "duration_ms": s.duration_ms,
                    "metadata": redact_trace_payload(s.metadata),
                    "error": redact_trace_payload(s.error) if s.error else None,
                }
                for s in self.spans
            ],
        }


# Bounded ring buffer of sanitized local traces for the Demo Centre & offline viewer
_LOCAL_TRACES: deque[WorkflowTrace] = deque(maxlen=200)
_LAST_EXPORT_ERROR: str | None = None


def _try_get_langfuse_client() -> Any | None:
    public_key = settings.LANGFUSE_PUBLIC_KEY or os.getenv("LANGFUSE_PUBLIC_KEY")
    secret_key = settings.LANGFUSE_SECRET_KEY or os.getenv("LANGFUSE_SECRET_KEY")
    host = settings.LANGFUSE_HOST or os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")
    if not public_key or not secret_key:
        return None
    try:
        from langfuse import Langfuse  # type: ignore[import-not-found]

        return Langfuse(public_key=public_key, secret_key=secret_key, host=host)
    except Exception as exc:  # pragma: no cover - optional dependency
        global _LAST_EXPORT_ERROR
        _LAST_EXPORT_ERROR = redact_trace_payload(str(exc))
        logger.warning("Langfuse unavailable; continuing with local sanitized traces.")
        return None


def start_trace(
    *,
    run_id: str,
    name: str,
    metadata: dict[str, Any] | None = None,
) -> WorkflowTrace:
    trace = WorkflowTrace(
        trace_id=f"tr-{uuid.uuid4().hex[:16]}",
        run_id=run_id,
        name=name,
        metadata=redact_trace_payload(metadata or {}),
    )
    _LOCAL_TRACES.append(trace)
    return trace


def add_span(
    trace: WorkflowTrace,
    *,
    stage_name: str,
    status: str = "OK",
    duration_ms: float | None = None,
    metadata: dict[str, Any] | None = None,
    error: str | None = None,
) -> TraceSpan:
    now_iso = _utc_now()
    span = TraceSpan(
        span_id=f"sp-{uuid.uuid4().hex[:12]}",
        parent_trace_id=trace.trace_id,
        stage_name=stage_name,
        status=status,
        started_at=now_iso,
        ended_at=now_iso,
        duration_ms=duration_ms,
        metadata=redact_trace_payload(metadata or {}),
        error=redact_trace_payload(error) if error else None,
    )
    trace.spans.append(span)
    return span


def finish_trace(trace: WorkflowTrace, *, status: str = "COMPLETED") -> dict[str, Any]:
    global _LAST_EXPORT_ERROR
    trace.status = status
    trace.ended_at = _utc_now()

    client = _try_get_langfuse_client()
    if client is not None:
        try:
            lf_trace = client.trace(
                id=trace.trace_id,
                name=trace.name,
                metadata=redact_trace_payload(trace.metadata),
            )
            for s in trace.spans:
                lf_trace.span(
                    name=s.stage_name,
                    metadata=redact_trace_payload(s.metadata),
                    level="ERROR" if s.status == "ERROR" else "DEFAULT",
                    status_message=redact_trace_payload(s.error) if s.error else None,
                )
            client.flush()
            trace.exported_to_langfuse = True
            _LAST_EXPORT_ERROR = None
        except Exception as exc:
            _LAST_EXPORT_ERROR = redact_trace_payload(str(exc))
            trace.exported_to_langfuse = False
            logger.warning("Failed to export trace to Langfuse; continuing safely.")

    return trace.to_dict()


def get_local_traces(limit: int = 50) -> list[dict[str, Any]]:
    items = list(_LOCAL_TRACES)
    items.reverse()
    return [t.to_dict() for t in items[:limit]]


def get_observability_status() -> dict[str, Any]:
    secret_set = bool(settings.LANGFUSE_SECRET_KEY or os.getenv("LANGFUSE_SECRET_KEY"))
    public_set = bool(settings.LANGFUSE_PUBLIC_KEY or os.getenv("LANGFUSE_PUBLIC_KEY"))
    configured = secret_set and public_set
    sdk_installed = False
    try:
        import langfuse  # type: ignore[import-not-found]  # noqa: F401

        sdk_installed = True
    except ImportError:
        sdk_installed = False

    return {
        "provider": "langfuse",
        "configured": configured,
        "sdk_installed": sdk_installed,
        "status": "active" if (configured and sdk_installed and not _LAST_EXPORT_ERROR) else "local_fallback",
        "pii_redaction_enabled": True,
        "secret_redaction_enabled": True,
        "private_chain_of_thought_logged": False,
        "local_sanitized_trace_count": len(_LOCAL_TRACES),
        "last_export_error": _LAST_EXPORT_ERROR,
    }
