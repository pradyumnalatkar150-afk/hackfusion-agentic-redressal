"""Deterministic Policy Engine for HackFusion Agentic Grievance Redressal.

Pure deterministic Python — NEVER calls an LLM or trusts client-supplied policy flags.

Non-overridable safety rules:
1. Sensitive grievances can NEVER be automatically resolved or closed.
2. Identity-hiding grievances can NEVER be automatically resolved or closed.
3. Low-confidence classifications require human review.
4. Missing mandatory information requires clarification.
5. RAG similarity scores cannot independently authorize resolution.
6. AUTO_ROUTE permission never implies permission to AUTO_RESOLVE.
7. Missing or invalid category metadata fails safe (denies automatic resolution/routing).
8. Every policy decision is recorded in `operational_audit_logs`.
"""

from __future__ import annotations

from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.operational import OperationalAuditLog
from app.models.reference import GrievanceCategory


class PolicyAction(str, Enum):
    AUTO_ROUTE = "AUTO_ROUTE"
    AUTO_RESOLVE = "AUTO_RESOLVE"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    REQUEST_CLARIFICATION = "REQUEST_CLARIFICATION"


class DecisionStatus(str, Enum):
    ALLOWED = "ALLOWED"
    DENIED = "DENIED"
    REQUIRED = "REQUIRED"


class PolicyDecision(BaseModel):
    permitted_action: PolicyAction
    decision_status: DecisionStatus
    reason_codes: list[str] = Field(default_factory=list)
    human_review_required: bool
    relevant_policy_rules: list[str] = Field(default_factory=list)
    category_id: str | None = None
    confidence: float | None = None


def _clamp_confidence(confidence: float | None) -> float | None:
    if confidence is None:
        return None
    if confidence < 0.0 or confidence > 1.0:
        return None
    return float(confidence)


def evaluate_policy(
    db: Session,
    *,
    proposed_action: PolicyAction,
    category_id: str | None,
    classification_confidence: float | None = None,
    missing_mandatory_fields: list[str] | None = None,
    rag_similarity_score: float | None = None,
    grievance_id: UUID | None = None,
    related_entity_type: str | None = None,
    related_entity_id: str | None = None,
    actor_type: str = "POLICY_ENGINE",
    actor_id: str | None = "deterministic-policy-v1",
    auto_route_threshold: float | None = None,
    auto_resolve_threshold: float | None = None,
    record_audit: bool = True,
) -> PolicyDecision:
    """Deterministically evaluate a proposed action against database category policy flags.

    Never accepts client-supplied `sensitive`, `identity_hiding`, or `ai_auto_close_allowed` flags.
    """
    route_min = (
        settings.POLICY_AUTO_ROUTE_MIN_CONFIDENCE
        if auto_route_threshold is None
        else auto_route_threshold
    )
    resolve_min = (
        settings.POLICY_AUTO_RESOLVE_MIN_CONFIDENCE
        if auto_resolve_threshold is None
        else auto_resolve_threshold
    )
    conf = _clamp_confidence(classification_confidence)
    missing = [f for f in (missing_mandatory_fields or []) if f and f.strip()]

    category: GrievanceCategory | None = None
    if category_id and category_id.strip():
        category = db.get(GrievanceCategory, category_id.strip())

    decision = _apply_rules(
        proposed_action=proposed_action,
        category_id=category_id.strip() if category_id else None,
        category=category,
        confidence=conf,
        missing_fields=missing,
        rag_similarity_score=rag_similarity_score,
        route_min=route_min,
        resolve_min=resolve_min,
    )

    if record_audit:
        audit_entry = OperationalAuditLog(
            grievance_id=grievance_id,
            actor_type=actor_type,
            actor_id=actor_id,
            action=f"POLICY_{proposed_action.value}_{decision.decision_status.value}",
            confidence=conf,
            policy_reason="; ".join(decision.reason_codes),
            related_entity_type=related_entity_type,
            related_entity_id=related_entity_id,
            details={
                "proposed_action": proposed_action.value,
                "permitted_action": decision.permitted_action.value,
                "decision_status": decision.decision_status.value,
                "human_review_required": decision.human_review_required,
                "relevant_policy_rules": decision.relevant_policy_rules,
                "reason_codes": decision.reason_codes,
                "category_id": decision.category_id,
                "rag_similarity_score": rag_similarity_score,
                "thresholds": {
                    "auto_route_min": route_min,
                    "auto_resolve_min": resolve_min,
                },
            },
        )
        db.add(audit_entry)
        db.flush()

    return decision


def _apply_rules(
    *,
    proposed_action: PolicyAction,
    category_id: str | None,
    category: GrievanceCategory | None,
    confidence: float | None,
    missing_fields: list[str],
    rag_similarity_score: float | None,
    route_min: float,
    resolve_min: float,
) -> PolicyDecision:
    reason_codes: list[str] = []
    rules: list[str] = []

    # Rule: Missing mandatory information requires clarification first
    if missing_fields and proposed_action in {
        PolicyAction.REQUEST_CLARIFICATION,
        PolicyAction.AUTO_ROUTE,
        PolicyAction.AUTO_RESOLVE,
    }:
        reason_codes.append("MISSING_MANDATORY_INFORMATION")
        rules.append("RULE_CLARIFICATION_ON_MISSING_FIELDS")
        return PolicyDecision(
            permitted_action=PolicyAction.REQUEST_CLARIFICATION,
            decision_status=(
                DecisionStatus.REQUIRED
                if proposed_action == PolicyAction.REQUEST_CLARIFICATION
                else DecisionStatus.DENIED
            ),
            reason_codes=reason_codes,
            human_review_required=bool(category and (category.sensitive or category.identity_hiding)),
            relevant_policy_rules=rules,
            category_id=category.category_id if category else category_id,
            confidence=confidence,
        )

    # Rule: Fail-safe if category metadata is missing or invalid
    if category is None:
        reason_codes.append("CATEGORY_METADATA_UNAVAILABLE")
        rules.append("RULE_FAIL_SAFE_UNKNOWN_CATEGORY")
        return PolicyDecision(
            permitted_action=PolicyAction.HUMAN_REVIEW,
            decision_status=(
                DecisionStatus.REQUIRED
                if proposed_action == PolicyAction.HUMAN_REVIEW
                else DecisionStatus.DENIED
            ),
            reason_codes=reason_codes,
            human_review_required=True,
            relevant_policy_rules=rules,
            category_id=category_id,
            confidence=confidence,
        )

    is_sensitive = bool(category.sensitive)
    is_identity_hiding = bool(category.identity_hiding)
    cat_human_review = bool(category.human_review_required)
    cat_auto_close = bool(category.ai_auto_close_allowed)

    # Explicit HUMAN_REVIEW request is always allowed/required
    if proposed_action == PolicyAction.HUMAN_REVIEW:
        if is_sensitive:
            reason_codes.append("SENSITIVE_CATEGORY_REQUIRES_HUMAN_REVIEW")
            rules.append("RULE_SENSITIVE_HUMAN_REVIEW")
        if is_identity_hiding:
            reason_codes.append("IDENTITY_HIDING_REQUIRES_HUMAN_REVIEW")
            rules.append("RULE_IDENTITY_HIDING_HUMAN_REVIEW")
        if not reason_codes:
            reason_codes.append("HUMAN_REVIEW_REQUESTED")
            rules.append("RULE_HUMAN_REVIEW_ALLOWED")
        return PolicyDecision(
            permitted_action=PolicyAction.HUMAN_REVIEW,
            decision_status=DecisionStatus.REQUIRED,
            reason_codes=reason_codes,
            human_review_required=True,
            relevant_policy_rules=rules,
            category_id=category.category_id,
            confidence=confidence,
        )

    # Explicit REQUEST_CLARIFICATION with no missing fields
    if proposed_action == PolicyAction.REQUEST_CLARIFICATION:
        return PolicyDecision(
            permitted_action=PolicyAction.REQUEST_CLARIFICATION,
            decision_status=DecisionStatus.ALLOWED,
            reason_codes=["CLARIFICATION_OPTIONAL"],
            human_review_required=is_sensitive or is_identity_hiding or cat_human_review,
            relevant_policy_rules=["RULE_CLARIFICATION_ALLOWED"],
            category_id=category.category_id,
            confidence=confidence,
        )

    # Rules for AUTO_RESOLVE
    if proposed_action == PolicyAction.AUTO_RESOLVE:
        if is_sensitive:
            reason_codes.append("SENSITIVE_AUTO_RESOLVE_FORBIDDEN")
            rules.append("RULE_NO_AUTO_RESOLVE_SENSITIVE")
        if is_identity_hiding:
            reason_codes.append("IDENTITY_HIDING_AUTO_RESOLVE_FORBIDDEN")
            rules.append("RULE_NO_AUTO_RESOLVE_IDENTITY_HIDING")
        if not cat_auto_close:
            reason_codes.append("CATEGORY_DISALLOWS_AI_AUTO_CLOSE")
            rules.append("RULE_CATEGORY_AI_AUTO_CLOSE_REQUIRED")
        if cat_human_review:
            reason_codes.append("CATEGORY_REQUIRES_HUMAN_REVIEW")
            rules.append("RULE_CATEGORY_HUMAN_REVIEW_REQUIRED")
        if rag_similarity_score is not None:
            # RAG similarity can NEVER independently authorize resolution
            rules.append("RULE_RAG_SIMILARITY_NON_AUTHORITATIVE")
            if confidence is None:
                reason_codes.append("RAG_SIMILARITY_CANNOT_AUTHORIZE_RESOLUTION")
        if confidence is None or confidence < resolve_min:
            reason_codes.append("CLASSIFICATION_CONFIDENCE_BELOW_AUTO_RESOLVE_THRESHOLD")
            rules.append("RULE_AUTO_RESOLVE_CONFIDENCE_THRESHOLD")

        if reason_codes:
            return PolicyDecision(
                permitted_action=PolicyAction.HUMAN_REVIEW,
                decision_status=DecisionStatus.DENIED,
                reason_codes=reason_codes,
                human_review_required=True,
                relevant_policy_rules=rules,
                category_id=category.category_id,
                confidence=confidence,
            )

        return PolicyDecision(
            permitted_action=PolicyAction.AUTO_RESOLVE,
            decision_status=DecisionStatus.ALLOWED,
            reason_codes=["AUTO_RESOLVE_POLICY_SATISFIED"],
            human_review_required=False,
            relevant_policy_rules=[
                "RULE_CATEGORY_AI_AUTO_CLOSE_REQUIRED",
                "RULE_AUTO_RESOLVE_CONFIDENCE_THRESHOLD",
            ],
            category_id=category.category_id,
            confidence=confidence,
        )

    # Rules for AUTO_ROUTE (never implies permission to AUTO_RESOLVE)
    if proposed_action == PolicyAction.AUTO_ROUTE:
        rules.append("RULE_AUTO_ROUTE_DOES_NOT_AUTHORIZE_RESOLVE")
        if confidence is None or confidence < route_min:
            reason_codes.append("CLASSIFICATION_CONFIDENCE_BELOW_AUTO_ROUTE_THRESHOLD")
            rules.append("RULE_AUTO_ROUTE_CONFIDENCE_THRESHOLD")
            return PolicyDecision(
                permitted_action=PolicyAction.HUMAN_REVIEW,
                decision_status=DecisionStatus.DENIED,
                reason_codes=reason_codes,
                human_review_required=True,
                relevant_policy_rules=rules,
                category_id=category.category_id,
                confidence=confidence,
            )

        must_review = is_sensitive or is_identity_hiding or cat_human_review
        if is_sensitive:
            reason_codes.append("SENSITIVE_ROUTING_WITH_MANDATORY_HUMAN_REVIEW")
            rules.append("RULE_SENSITIVE_HUMAN_REVIEW")
        if is_identity_hiding:
            reason_codes.append("IDENTITY_HIDING_ROUTING_WITH_MANDATORY_HUMAN_REVIEW")
            rules.append("RULE_IDENTITY_HIDING_HUMAN_REVIEW")
        if not reason_codes:
            reason_codes.append("AUTO_ROUTE_POLICY_SATISFIED")

        return PolicyDecision(
            permitted_action=PolicyAction.AUTO_ROUTE,
            decision_status=DecisionStatus.ALLOWED,
            reason_codes=reason_codes,
            human_review_required=must_review,
            relevant_policy_rules=rules,
            category_id=category.category_id,
            confidence=confidence,
        )

    # Defensive fallback — fail safe
    return PolicyDecision(
        permitted_action=PolicyAction.HUMAN_REVIEW,
        decision_status=DecisionStatus.DENIED,
        reason_codes=["UNKNOWN_PROPOSED_ACTION"],
        human_review_required=True,
        relevant_policy_rules=["RULE_FAIL_SAFE_UNKNOWN_ACTION"],
        category_id=category.category_id,
        confidence=confidence,
    )


def evaluate_draft_policies(
    db: Session,
    *,
    category_id: str | None,
    classification_confidence: float | None,
    missing_mandatory_fields: list[str] | None = None,
    related_entity_type: str | None = None,
    related_entity_id: str | None = None,
) -> dict[str, Any]:
    """Convenience helper evaluating both AUTO_ROUTE and AUTO_RESOLVE separately."""
    route = evaluate_policy(
        db,
        proposed_action=PolicyAction.AUTO_ROUTE,
        category_id=category_id,
        classification_confidence=classification_confidence,
        missing_mandatory_fields=missing_mandatory_fields,
        related_entity_type=related_entity_type,
        related_entity_id=related_entity_id,
    )
    resolve = evaluate_policy(
        db,
        proposed_action=PolicyAction.AUTO_RESOLVE,
        category_id=category_id,
        classification_confidence=classification_confidence,
        missing_mandatory_fields=missing_mandatory_fields,
        related_entity_type=related_entity_type,
        related_entity_id=related_entity_id,
    )
    return {
        "auto_route": route,
        "auto_resolve": resolve,
    }
