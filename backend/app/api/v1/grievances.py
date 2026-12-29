import math
from datetime import date, datetime, time, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agents import tools
from app.database.connection import get_db
from app.models.governance import CitizenDispute
from app.models.operational import GrievanceStatusHistory, OperationalGrievance
from app.schemas.operational import (
    OperationalGrievancePage,
    OperationalGrievanceResponse,
    StatusHistoryItem,
)

router = APIRouter(prefix="/grievances", tags=["Grievances"])


@router.get("", response_model=OperationalGrievancePage)
def list_grievances(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=40),
    category_id: str | None = Query(default=None, max_length=20),
    department_id: str | None = Query(default=None, max_length=20),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    db: Session = Depends(get_db),
) -> OperationalGrievancePage:
    try:
        filters = []
        if status_filter:
            filters.append(func.upper(OperationalGrievance.status) == status_filter.strip().upper())
        if category_id:
            filters.append(OperationalGrievance.category_id == category_id.strip())
        if department_id:
            filters.append(OperationalGrievance.department_id == department_id.strip())
        if date_from:
            filters.append(
                OperationalGrievance.submitted_at
                >= datetime.combine(date_from, time.min, tzinfo=timezone.utc)
            )
        if date_to:
            filters.append(
                OperationalGrievance.submitted_at
                <= datetime.combine(date_to, time.max, tzinfo=timezone.utc)
            )

        count_stmt = select(func.count()).select_from(OperationalGrievance)
        data_stmt = select(OperationalGrievance).order_by(OperationalGrievance.submitted_at.desc())
        if filters:
            count_stmt = count_stmt.where(*filters)
            data_stmt = data_stmt.where(*filters)

        total = int(db.scalar(count_stmt) or 0)
        offset = (page - 1) * page_size
        items = list(db.scalars(data_stmt.offset(offset).limit(page_size)).all())
        total_pages = math.ceil(total / page_size) if total > 0 else 0

        return OperationalGrievancePage(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
            items=items,
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database error while listing grievances.",
        ) from exc


@router.get("/{grievance_id}", response_model=OperationalGrievanceResponse)
def get_grievance(
    grievance_id: UUID,
    db: Session = Depends(get_db),
) -> OperationalGrievance:
    try:
        grievance = db.get(OperationalGrievance, grievance_id)
        if grievance is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found.",
            )
        return grievance
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database error while retrieving grievance.",
        ) from exc


@router.get("/{grievance_id}/history", response_model=list[StatusHistoryItem])
def get_grievance_status_history(
    grievance_id: UUID,
    db: Session = Depends(get_db),
) -> list[GrievanceStatusHistory]:
    try:
        grievance = db.get(OperationalGrievance, grievance_id)
        if grievance is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Grievance not found.",
            )
        stmt = (
            select(GrievanceStatusHistory)
            .where(GrievanceStatusHistory.grievance_id == grievance_id)
            .order_by(GrievanceStatusHistory.created_at.asc())
        )
        return list(db.scalars(stmt).all())
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database error while retrieving status history.",
        ) from exc


class CitizenFeedbackActionRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)
    actor_id: str | None = Field(default=None, max_length=100)


class CitizenDisputeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    grievance_id: UUID
    outcome: str
    reason: str | None = None
    actor_id: str | None = None
    created_at: datetime


@router.post("/{grievance_id}/confirm-resolution", response_model=CitizenDisputeResponse)
def confirm_resolution(
    grievance_id: UUID,
    payload: CitizenFeedbackActionRequest,
    db: Session = Depends(get_db),
) -> CitizenDispute:
    """Citizen explicitly confirms a resolved grievance, transitioning it to CLOSED."""
    grievance = db.get(OperationalGrievance, grievance_id)
    if grievance is None:
        raise HTTPException(status_code=404, detail="Grievance not found.")
    old_status = grievance.status.upper()
    if old_status != "RESOLVED":
        raise HTTPException(
            status_code=409,
            detail=f"Only RESOLVED grievances can be confirmed closed (current: {old_status}).",
        )
    grievance.status = "CLOSED"
    db.add(
        GrievanceStatusHistory(
            grievance_id=grievance.id,
            from_status=old_status,
            to_status="CLOSED",
            changed_by_actor_type="CITIZEN",
            changed_by_actor_id=payload.actor_id,
            reason=payload.reason or "Citizen confirmed satisfactory resolution.",
        )
    )
    dispute = CitizenDispute(
        grievance_id=grievance.id,
        outcome="CONFIRMED_CLOSED",
        reason=payload.reason or "Citizen confirmed resolution.",
        actor_id=payload.actor_id,
    )
    db.add(dispute)
    tools.record_audit_event(
        db,
        grievance_id=grievance.id,
        actor_type="CITIZEN",
        actor_id=payload.actor_id,
        action="CITIZEN_CONFIRMED_RESOLUTION",
        policy_reason="Explicit citizen confirmation closed the grievance.",
        related_entity_type="operational_grievances",
        related_entity_id=str(grievance.id),
    )
    db.commit()
    db.refresh(dispute)
    return dispute


@router.post("/{grievance_id}/dispute", response_model=CitizenDisputeResponse)
def dispute_resolution(
    grievance_id: UUID,
    payload: CitizenFeedbackActionRequest,
    db: Session = Depends(get_db),
) -> CitizenDispute:
    """Citizen disputes a resolved/closed grievance -> auto-reopens to IN_PROGRESS and queues human review."""
    grievance = db.get(OperationalGrievance, grievance_id)
    if grievance is None:
        raise HTTPException(status_code=404, detail="Grievance not found.")
    old_status = grievance.status.upper()
    if old_status not in {"RESOLVED", "CLOSED"}:
        raise HTTPException(
            status_code=409,
            detail=f"Only RESOLVED or CLOSED grievances can be disputed (current: {old_status}).",
        )
    reason_text = payload.reason or "Citizen disputed resolution and requested reopening."
    grievance.status = "IN_PROGRESS"
    db.add(
        GrievanceStatusHistory(
            grievance_id=grievance.id,
            from_status=old_status,
            to_status="IN_PROGRESS",
            changed_by_actor_type="CITIZEN",
            changed_by_actor_id=payload.actor_id,
            reason=f"Auto-reopened on citizen dispute: {reason_text}",
        )
    )
    dispute = CitizenDispute(
        grievance_id=grievance.id,
        outcome="DISPUTED_REOPENED",
        reason=reason_text,
        actor_id=payload.actor_id,
    )
    db.add(dispute)
    tools.create_human_review_idempotent(
        db,
        grievance_id=grievance.id,
        review_reason=f"CITIZEN_DISPUTE_REOPEN: {reason_text}"[:200],
        reviewer_role="SUPERVISOR",
    )
    tools.record_audit_event(
        db,
        grievance_id=grievance.id,
        actor_type="CITIZEN",
        actor_id=payload.actor_id,
        action="CITIZEN_DISPUTED_REOPENED",
        policy_reason="Grievance automatically reopened and queued for supervisor review.",
        related_entity_type="operational_grievances",
        related_entity_id=str(grievance.id),
    )
    db.commit()
    db.refresh(dispute)
    return dispute


@router.get("/{grievance_id}/disputes", response_model=list[CitizenDisputeResponse])
def list_disputes(
    grievance_id: UUID,
    db: Session = Depends(get_db),
) -> list[CitizenDispute]:
    grievance = db.get(OperationalGrievance, grievance_id)
    if grievance is None:
        raise HTTPException(status_code=404, detail="Grievance not found.")
    stmt = (
        select(CitizenDispute)
        .where(CitizenDispute.grievance_id == grievance_id)
        .order_by(CitizenDispute.created_at.desc())
    )
    return list(db.scalars(stmt).all())
