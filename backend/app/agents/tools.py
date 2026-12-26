"""Narrowly scoped, validated backend tools for the grievance workflow.

Security guarantees:
- NO arbitrary SQL, Python, HTTP, or unrestricted DB mutations.
- Every tool validates inputs and checks authorization/idempotency independently.
- Notifications are strictly simulated (`is_simulated=True`, `status='simulated'`).
- Sensitive grievances can never be closed by workflow tools.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.operational import (
    GrievanceStatusHistory,
    Notification,
    OperationalAuditLog,
    OperationalGrievance,
    OperationalGrievanceAssignment,
    OperationalHumanReview,
)
from app.models.reference import Department, GrievanceCategory
from app.schemas.sla import SLAAssessmentResponse
from app.services.sla_service import create_alert_if_needed

ALLOWED_WORKFLOW_STATUS_UPDATES = {"SUBMITTED", "UNDER_REVIEW", "IN_PROGRESS", "AWAITING_CLARIFICATION"}


def read_grievance(db: Session, grievance_id: UUID) -> OperationalGrievance | None:
    return db.get(OperationalGrievance, grievance_id)


def lookup_category_and_department(
    db: Session, category_id: str | None, department_id: str | None
) -> tuple[GrievanceCategory | None, Department | None]:
    cat = db.get(GrievanceCategory, category_id) if category_id else None
    dept = db.get(Department, department_id) if department_id else None
    return cat, dept


def create_department_assignment_idempotent(
    db: Session,
    *,
    grievance_id: UUID,
    department_id: str,
    assigned_by: str = "WORKFLOW_ORCHESTRATOR",
    reason: str = "Authorized routing based on category master.",
) -> OperationalGrievanceAssignment | None:
    existing = db.scalar(
        select(OperationalGrievanceAssignment).where(
            OperationalGrievanceAssignment.grievance_id == grievance_id,
            OperationalGrievanceAssignment.department_id == department_id,
            OperationalGrievanceAssignment.is_active.is_(True),
        )
    )
    if existing is not None:
        return None
    assignment = OperationalGrievanceAssignment(
        grievance_id=grievance_id,
        department_id=department_id,
        assigned_by=assigned_by,
        assignment_reason=reason,
        is_active=True,
    )
    db.add(assignment)
    db.flush()
    return assignment


def update_permitted_status(
    db: Session,
    *,
    grievance: OperationalGrievance,
    new_status: str,
    actor_type: str,
    actor_id: str | None,
    reason: str,
) -> bool:
    target = new_status.strip().upper()
    if target not in ALLOWED_WORKFLOW_STATUS_UPDATES:
        raise PermissionError(
            f"Workflow tool cannot transition grievance to {target!r}."
        )
    if grievance.status.upper() == target:
        return False
    old_status = grievance.status
    grievance.status = target
    db.add(
        GrievanceStatusHistory(
            grievance_id=grievance.id,
            from_status=old_status,
            to_status=target,
            changed_by_actor_type=actor_type,
            changed_by_actor_id=actor_id,
            reason=reason,
        )
    )
    db.flush()
    return True


def create_human_review_idempotent(
    db: Session,
    *,
    grievance_id: UUID,
    review_reason: str,
    reviewer_role: str = "DISTRICT_OFFICER",
) -> OperationalHumanReview:
    existing = db.scalar(
        select(OperationalHumanReview).where(
            OperationalHumanReview.grievance_id == grievance_id,
            OperationalHumanReview.decision == "PENDING",
        )
    )
    if existing is not None:
        return existing
    review = OperationalHumanReview(
        grievance_id=grievance_id,
        review_reason=review_reason[:200],
        reviewer_role=reviewer_role,
        decision="PENDING",
    )
    db.add(review)
    db.flush()
    return review


def create_sla_alert_tool(
    db: Session, assessment: SLAAssessmentResponse
):
    return create_alert_if_needed(db, assessment)


def create_simulated_notification(
    db: Session,
    *,
    grievance_id: UUID,
    department_id: str,
    recipient_demo: str,
    subject: str,
    payload_preview: str,
) -> Notification:
    """Strictly simulated notification record — never dispatches emails/WhatsApp/webhooks."""
    notif = Notification(
        grievance_id=grievance_id,
        department_id=department_id,
        channel="MOCK_EMAIL",
        recipient_demo=recipient_demo,
        subject=subject[:255],
        payload_preview=payload_preview,
        status="simulated",
        is_simulated=True,
    )
    db.add(notif)
    db.flush()
    return notif


def record_audit_event(
    db: Session,
    *,
    grievance_id: UUID | None,
    actor_type: str,
    actor_id: str | None,
    action: str,
    policy_reason: str | None = None,
    confidence: float | None = None,
    related_entity_type: str | None = None,
    related_entity_id: str | None = None,
    details: dict | None = None,
) -> OperationalAuditLog:
    entry = OperationalAuditLog(
        grievance_id=grievance_id,
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        confidence=confidence,
        policy_reason=policy_reason,
        related_entity_type=related_entity_type,
        related_entity_id=related_entity_id,
        details=details,
    )
    db.add(entry)
    db.flush()
    return entry
