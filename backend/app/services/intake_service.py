"""Multilingual AI Grievance Intake Service (Marathi, Hindi, English).

Accepts both typed complaints and voice transcripts (from Task 3).
- Redacts PII before calling external Gemini API.
- Uses actual category master from PostgreSQL; rejects hallucinated category IDs.
- Never lets the LLM set sensitivity/identity-hiding flags or override policy.
- Runs every extraction through the deterministic policy engine.
- Can populate an unsubmitted draft, but NEVER auto-submits or auto-closes.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Protocol
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.operational import GrievanceDraft
from app.models.reference import GrievanceCategory
from app.schemas.intake import LLMExtractionResult, TextIntakeResponse
from app.services.pii_redaction import redact_pii
from app.services.policy_engine import evaluate_draft_policies


class IntakeProviderError(RuntimeError):
    """Raised on Gemini API timeouts, rate limits, malformed JSON, or HTTP failures."""


class ExtractionProvider(Protocol):
    def extract(
        self,
        *,
        redacted_text: str,
        categories: list[dict[str, str]],
    ) -> dict: ...


class GeminiExtractionProvider:
    """Calls Gemini REST API using stdlib urllib (zero extra SDK dependency)."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        self.model = model or settings.GEMINI_MODEL
        self.timeout_seconds = timeout_seconds or settings.GEMINI_TIMEOUT_SECONDS

    def extract(
        self,
        *,
        redacted_text: str,
        categories: list[dict[str, str]],
    ) -> dict:
        if not self.api_key:
            raise IntakeProviderError("GEMINI_API_KEY is not configured.")

        catalog = json.dumps(categories, ensure_ascii=False)
        prompt = (
            "You are a multilingual civic grievance intake extractor supporting "
            "Marathi, Hindi, English, colloquial phrasing, spelling mistakes, and code-mixed text.\n"
            "Return ONLY a valid JSON object with these exact keys:\n"
            "  original_text (string),\n"
            "  detected_language (string or null: 'mr', 'hi', 'en', or 'mixed'),\n"
            "  normalized_description (string or null in English),\n"
            "  suggested_category_id (must be one of the category_id values below, or null),\n"
            "  suggested_location (string or null),\n"
            "  suggested_urgency ('LOW'|'MEDIUM'|'HIGH'|'CRITICAL' or null),\n"
            "  missing_information (list of strings),\n"
            "  clarification_questions (list of strings),\n"
            "  classification_confidence (float 0.0-1.0 or null).\n"
            "Rules:\n"
            "- Unknown information MUST be null, never fabricated.\n"
            "- NEVER invent category IDs.\n"
            "- NEVER output sensitive or identity_hiding flags.\n\n"
            f"Valid categories:\n{catalog}\n\n"
            f"Complaint text:\n{redacted_text}"
        )

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={self.api_key}"
        )
        body = json.dumps(
            {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                raw_payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                raise IntakeProviderError("Gemini API rate limit exceeded.") from exc
            detail_msg = ""
            try:
                err_body = json.loads(exc.read().decode("utf-8", errors="ignore"))
                detail_msg = str(err_body.get("error", {}).get("message") or "")[:200]
            except Exception:
                detail_msg = ""
            safe_detail = detail_msg.replace(self.api_key or "", "[REDACTED]") if detail_msg else ""
            suffix = f" ({safe_detail})" if safe_detail else ""
            raise IntakeProviderError(f"Gemini API HTTP error: {exc.code}{suffix}.") from exc
        except urllib.error.URLError as exc:
            raise IntakeProviderError("Gemini API connection failed or timed out.") from exc
        except (TimeoutError, json.JSONDecodeError) as exc:
            raise IntakeProviderError("Gemini API returned invalid response or timed out.") from exc

        try:
            content_text = raw_payload["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(content_text)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise IntakeProviderError("Malformed JSON returned by Gemini model.") from exc

        if not isinstance(parsed, dict):
            raise IntakeProviderError("Gemini model response must be a JSON object.")
        return parsed


def process_text_intake(
    db: Session,
    *,
    original_text: str,
    source: str = "text",
    draft_id: UUID | None = None,
    provider: ExtractionProvider | None = None,
) -> TextIntakeResponse:
    """Extract structured complaint data, validate, run policy engine, and optionally update draft."""
    if not original_text or not original_text.strip():
        raise ValueError("Complaint text must not be empty.")

    cleaned_original = original_text.strip()
    redacted_text, redacted_types = redact_pii(cleaned_original)

    # Fetch real category master from PostgreSQL
    db_categories = list(
        db.scalars(select(GrievanceCategory).order_by(GrievanceCategory.category_id)).all()
    )
    valid_cat_map = {c.category_id: c for c in db_categories}
    category_prompt_list = [
        {
            "category_id": c.category_id,
            "category": c.category,
            "subcategory": c.subcategory,
        }
        for c in db_categories
    ]

    active_provider = provider or GeminiExtractionProvider()
    raw_extraction = active_provider.extract(
        redacted_text=redacted_text,
        categories=category_prompt_list,
    )

    if not isinstance(raw_extraction, dict):
        raise IntakeProviderError("Extraction provider returned a non-dict payload.")

    # Never allow LLM to override original_text or inject sensitive/identity_hiding flags
    sanitized_payload = {
        "original_text": cleaned_original,
        "detected_language": raw_extraction.get("detected_language"),
        "normalized_description": raw_extraction.get("normalized_description"),
        "suggested_category_id": raw_extraction.get("suggested_category_id"),
        "suggested_location": raw_extraction.get("suggested_location"),
        "suggested_urgency": raw_extraction.get("suggested_urgency"),
        "missing_information": raw_extraction.get("missing_information") or [],
        "clarification_questions": raw_extraction.get("clarification_questions") or [],
        "classification_confidence": raw_extraction.get("classification_confidence"),
    }

    try:
        extraction = LLMExtractionResult.model_validate(sanitized_payload)
    except ValidationError as exc:
        raise IntakeProviderError(f"Extraction schema validation failed: {exc}") from exc

    # Reject hallucinated / unknown category IDs
    category = None
    if extraction.suggested_category_id:
        candidate = extraction.suggested_category_id.strip()
        if candidate in valid_cat_map:
            category = valid_cat_map[candidate]
        else:
            extraction.suggested_category_id = None
            if "valid_category_id" not in extraction.missing_information:
                extraction.missing_information.append("valid_category_id")

    # Determine missing mandatory info for policy check
    missing_for_policy = list(extraction.missing_information)
    if not extraction.suggested_category_id and "category_id" not in missing_for_policy:
        missing_for_policy.append("category_id")

    # Evaluate deterministically using DB category master flags ONLY
    decisions = evaluate_draft_policies(
        db,
        category_id=category.category_id if category else None,
        classification_confidence=extraction.classification_confidence,
        missing_mandatory_fields=missing_for_policy,
        related_entity_type="grievance_drafts" if draft_id else None,
        related_entity_id=str(draft_id) if draft_id else None,
    )
    route_policy = decisions["auto_route"]
    resolve_policy = decisions["auto_resolve"]

    # Populate unsubmitted draft if requested (never auto-submit)
    populated_draft_id: UUID | None = None
    if draft_id is not None:
        draft = db.get(GrievanceDraft, draft_id)
        if draft is None:
            raise LookupError("Draft not found.")
        if draft.is_submitted:
            raise PermissionError("Submitted drafts cannot be modified.")
        draft.complaint_text = cleaned_original
        if category is not None:
            draft.category_id = category.category_id
            draft.department_id = category.department_id
        if extraction.suggested_location:
            draft.broad_location_locality = extraction.suggested_location.strip()[:150]
        db.commit()
        populated_draft_id = draft.id
    else:
        db.commit()

    return TextIntakeResponse(
        original_text=cleaned_original,
        detected_language=extraction.detected_language,
        normalized_description=extraction.normalized_description,
        suggested_category_id=category.category_id if category else None,
        suggested_location=extraction.suggested_location,
        suggested_urgency=extraction.suggested_urgency,
        missing_information=extraction.missing_information,
        clarification_questions=extraction.clarification_questions,
        classification_confidence=extraction.classification_confidence,
        sensitive=bool(category.sensitive) if category else False,
        identity_hiding=bool(category.identity_hiding) if category else False,
        human_review_required=bool(
            route_policy.human_review_required or resolve_policy.human_review_required
        ),
        route_policy=route_policy,
        resolve_policy=resolve_policy,
        redacted_pii_types=redacted_types,
        draft_id=populated_draft_id,
        source=source,
        auto_submitted=False,
    )
