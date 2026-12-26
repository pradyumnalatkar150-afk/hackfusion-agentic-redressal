"""Intelligent Duplicate Detection and Incident Grouping.

Reuses the existing embedding infrastructure (`grievance_embeddings` + `EmbeddingProvider`).

Safety guarantees:
- NEVER merges, deletes, or silently moves individual grievance records.
- Preserves every grievance's unique reference number, status, and history.
- Prevents duplicate `incident_members` rows via database UniqueConstraint + transactions.
- Contradictory locations (different taluka) are never auto-grouped.
- Ambiguous matches require human review.
- Every detection and grouping decision is recorded in `operational_audit_logs`.
- Never auto-closes any grievance because it belongs to an incident.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.embedding import GrievanceEmbedding
from app.models.operational import (
    IncidentMember,
    OperationalAuditLog,
    OperationalGrievance,
    OperationalIncident,
)
from app.schemas.incidents import (
    DetectDuplicatesResponse,
    DuplicateCandidateResult,
    SignalScores,
)
from app.services.embedding_providers import (
    EmbeddingProvider,
    compute_content_hash,
    cosine_similarity,
    get_embedding_provider,
)

ELIGIBLE_STATUSES = {"SUBMITTED", "IN_PROGRESS", "OPEN", "UNDER_REVIEW"}

WEIGHT_SEMANTIC = 0.50
WEIGHT_LOCATION = 0.25
WEIGHT_CATEGORY = 0.15
WEIGHT_TIME = 0.10


def _ensure_operational_embedding(
    db: Session,
    grievance: OperationalGrievance,
    provider: EmbeddingProvider,
) -> list[float]:
    doc_text = (
        f"Category: {grievance.category_id}\n"
        f"Location: {grievance.broad_location_taluka}, {grievance.broad_location_locality}\n"
        f"Complaint: {grievance.complaint_text}"
    )
    content_hash = compute_content_hash(doc_text)
    existing = db.scalar(
        select(GrievanceEmbedding).where(
            GrievanceEmbedding.source_type == "operational",
            GrievanceEmbedding.source_id == str(grievance.id),
            GrievanceEmbedding.embedding_model == provider.model,
        )
    )
    if existing is not None and existing.content_hash == content_hash:
        return list(existing.embedding)

    vec = provider.embed(doc_text)
    if existing is None:
        db.add(
            GrievanceEmbedding(
                source_type="operational",
                source_id=str(grievance.id),
                content_hash=content_hash,
                embedding_model=provider.model,
                embedding_dimensions=len(vec),
                embedding=vec,
            )
        )
    else:
        existing.content_hash = content_hash
        existing.embedding_dimensions = len(vec)
        existing.embedding = vec
    db.flush()
    return vec


def _location_score(a: OperationalGrievance, b: OperationalGrievance) -> tuple[float, bool]:
    taluka_a = a.broad_location_taluka.strip().lower()
    taluka_b = b.broad_location_taluka.strip().lower()
    loc_a = a.broad_location_locality.strip().lower()
    loc_b = b.broad_location_locality.strip().lower()

    if taluka_a != taluka_b:
        return 0.0, True  # contradictory location
    if loc_a == loc_b:
        return 1.0, False
    return 0.5, False


def _time_score(a: OperationalGrievance, b: OperationalGrievance, window_days: int) -> float:
    ta = a.submitted_at
    tb = b.submitted_at
    if ta.tzinfo is None:
        ta = ta.replace(tzinfo=timezone.utc)
    if tb.tzinfo is None:
        tb = tb.replace(tzinfo=timezone.utc)
    delta_days = abs((ta - tb).total_seconds()) / 86400.0
    if delta_days >= window_days:
        return 0.0
    return max(0.0, 1.0 - (delta_days / max(1, window_days)))


def score_pair(
    source: OperationalGrievance,
    candidate: OperationalGrievance,
    semantic_sim: float,
    *,
    time_window_days: int | None = None,
    match_threshold: float | None = None,
    ambiguous_threshold: float | None = None,
) -> tuple[float, SignalScores, str, str]:
    """Deterministic multi-signal duplicate scoring."""
    window = time_window_days if time_window_days is not None else settings.DUPLICATE_TIME_WINDOW_DAYS
    match_min = match_threshold if match_threshold is not None else settings.DUPLICATE_MATCH_THRESHOLD
    amb_min = ambiguous_threshold if ambiguous_threshold is not None else settings.DUPLICATE_AMBIGUOUS_THRESHOLD

    sem = max(0.0, min(1.0, float(semantic_sim)))
    loc, contradictory = _location_score(source, candidate)
    cat = 1.0 if source.category_id == candidate.category_id else 0.0
    t_prox = _time_score(source, candidate, window)

    overall = round(
        WEIGHT_SEMANTIC * sem
        + WEIGHT_LOCATION * loc
        + WEIGHT_CATEGORY * cat
        + WEIGHT_TIME * t_prox,
        4,
    )
    signals = SignalScores(
        semantic_similarity=round(sem, 4),
        location_score=round(loc, 4),
        category_score=round(cat, 4),
        time_proximity_score=round(t_prox, 4),
    )

    if contradictory:
        return (
            overall,
            signals,
            "NO_MATCH",
            "Contradictory locations (different talukas); not grouped.",
        )

    if overall >= match_min and loc >= 1.0 and sem >= 0.70:
        return (
            overall,
            signals,
            "MATCH_ASSOCIATE",
            "High semantic similarity, same locality, matching context within time window.",
        )

    if overall >= amb_min and sem >= 0.55:
        return (
            overall,
            signals,
            "AMBIGUOUS_HUMAN_REVIEW",
            "Moderate overlap across signals; requires human review before grouping.",
        )

    return (
        overall,
        signals,
        "NO_MATCH",
        "Insufficient similarity or time/location alignment.",
    )


def _add_member_safely(
    db: Session,
    *,
    incident_id: UUID,
    grievance: OperationalGrievance,
    reason: str,
) -> bool:
    """Insert an incident member if absent without raising on duplicate."""
    existing = db.scalar(
        select(IncidentMember).where(
            IncidentMember.incident_id == incident_id,
            IncidentMember.grievance_id == grievance.id,
        )
    )
    if existing is not None:
        return False
    db.add(
        IncidentMember(
            incident_id=incident_id,
            grievance_id=grievance.id,
            grievance_reference_number=grievance.reference_number,
            linked_reason=reason[:255],
        )
    )
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return False
    return True


def detect_and_group_duplicates(
    db: Session,
    *,
    grievance_id: UUID,
    auto_group: bool = True,
    provider: EmbeddingProvider | None = None,
) -> DetectDuplicatesResponse:
    """Detect potential duplicate grievances and optionally associate with an incident."""
    source = db.get(OperationalGrievance, grievance_id)
    if source is None:
        raise LookupError("Operational grievance not found.")

    active_provider = provider or get_embedding_provider()
    source_vec = _ensure_operational_embedding(db, source, active_provider)

    # Check if source already belongs to an incident (never silently move it)
    source_membership = db.scalar(
        select(IncidentMember).where(IncidentMember.grievance_id == source.id)
    )

    # Fetch eligible other operational grievances
    others = list(
        db.scalars(
            select(OperationalGrievance).where(
                OperationalGrievance.id != source.id,
                OperationalGrievance.status.in_(ELIGIBLE_STATUSES),
            )
        ).all()
    )

    candidates: list[DuplicateCandidateResult] = []
    for cand in others:
        cand_vec = _ensure_operational_embedding(db, cand, active_provider)
        sem = cosine_similarity(source_vec, cand_vec)
        overall, signals, decision, explanation = score_pair(source, cand, sem)

        cand_membership = db.scalar(
            select(IncidentMember).where(IncidentMember.grievance_id == cand.id)
        )
        if decision != "NO_MATCH":
            candidates.append(
                DuplicateCandidateResult(
                    candidate_grievance_id=cand.id,
                    candidate_reference_number=cand.reference_number,
                    existing_incident_id=(
                        cand_membership.incident_id if cand_membership else None
                    ),
                    overall_score=overall,
                    signal_scores=signals,
                    decision=decision,
                    explanation=explanation,
                )
            )

    candidates.sort(key=lambda c: c.overall_score, reverse=True)

    strong_matches = [c for c in candidates if c.decision == "MATCH_ASSOCIATE"]
    ambiguous = [c for c in candidates if c.decision == "AMBIGUOUS_HUMAN_REVIEW"]

    overall_decision = "NO_MATCH"
    human_review_required = False
    incident: OperationalIncident | None = None
    summary_explanation = "No matching incidents or duplicate candidates found."

    if strong_matches:
        overall_decision = "MATCH_ASSOCIATE"
        best = strong_matches[0]
        summary_explanation = best.explanation

        if auto_group:
            if source_membership is not None:
                incident = db.get(OperationalIncident, source_membership.incident_id)
                summary_explanation = (
                    "Grievance already associated with an incident; preserved without moving."
                )
            elif best.existing_incident_id is not None:
                incident = db.get(OperationalIncident, best.existing_incident_id)
            else:
                now = datetime.now(timezone.utc)
                incident_code = f"INC-{now.year}-{secrets.token_hex(4).upper()}"
                incident = OperationalIncident(
                    incident_code=incident_code,
                    title=f"{source.broad_location_locality}: {source.complaint_text[:80]}",
                    summary=f"Grouped incident created from matching grievances including {source.reference_number}.",
                    category_id=source.category_id,
                    department_id=source.department_id,
                    broad_location_taluka=source.broad_location_taluka,
                    broad_location_locality=source.broad_location_locality,
                    status="OPEN",
                    severity=source.priority,
                )
                db.add(incident)
                db.flush()

            if incident is not None:
                best_cand_obj = db.get(OperationalGrievance, best.candidate_grievance_id)
                if source_membership is None:
                    _add_member_safely(
                        db,
                        incident_id=incident.id,
                        grievance=source,
                        reason=f"score={best.overall_score}: {best.explanation}",
                    )
                if best_cand_obj is not None and best.existing_incident_id is None:
                    _add_member_safely(
                        db,
                        incident_id=incident.id,
                        grievance=best_cand_obj,
                        reason=f"score={best.overall_score}: {best.explanation}",
                    )
    elif ambiguous:
        overall_decision = "AMBIGUOUS_HUMAN_REVIEW"
        human_review_required = True
        summary_explanation = (
            f"{len(ambiguous)} ambiguous candidate(s) found; flagged for human review without auto-grouping."
        )

    # Audit every detection & grouping decision
    db.add(
        OperationalAuditLog(
            grievance_id=source.id,
            actor_type="DUPLICATE_DETECTOR",
            actor_id="deterministic-duplicate-v1",
            action=f"DUPLICATE_{overall_decision}",
            confidence=candidates[0].overall_score if candidates else None,
            policy_reason=summary_explanation,
            related_entity_type="operational_incidents" if incident else "operational_grievances",
            related_entity_id=str(incident.id) if incident else str(source.id),
            details={
                "auto_group": auto_group,
                "candidate_count": len(candidates),
                "human_review_required": human_review_required,
                "top_candidate_score": candidates[0].overall_score if candidates else None,
                "incident_code": incident.incident_code if incident else None,
            },
        )
    )
    db.commit()

    return DetectDuplicatesResponse(
        grievance_id=source.id,
        reference_number=source.reference_number,
        decision=overall_decision,
        human_review_required=human_review_required,
        incident_id=incident.id if incident else None,
        incident_code=incident.incident_code if incident else None,
        candidates=candidates,
        explanation=summary_explanation,
    )
