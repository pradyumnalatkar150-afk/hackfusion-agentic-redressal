"""Lightweight PII redaction before sending text to external LLM APIs."""

from __future__ import annotations

import re

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_AADHAAR_RE = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_PHONE_RE = re.compile(r"(?:\+91[\s-]?)?\b[6-9]\d{9}\b")


def redact_pii(text: str) -> tuple[str, list[str]]:
    """Redact common personal identifiers before external API calls.

    Returns (redacted_text, list_of_redacted_types).
    """
    redacted = text
    found: list[str] = []

    for label, pattern, token in (
        ("EMAIL", _EMAIL_RE, "[REDACTED_EMAIL]"),
        ("AADHAAR", _AADHAAR_RE, "[REDACTED_AADHAAR]"),
        ("PAN", _PAN_RE, "[REDACTED_PAN]"),
        ("PHONE", _PHONE_RE, "[REDACTED_PHONE]"),
    ):
        updated, count = pattern.subn(token, redacted)
        if count:
            found.append(label)
            redacted = updated

    return redacted, found
