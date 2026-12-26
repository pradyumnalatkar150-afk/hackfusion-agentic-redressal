"""Officer read endpoints for human-review queue, audit logs, and observability status."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.operational import OperationalAuditLog, OperationalHumanReview
from app.services.observability import get_local_traces, get_observability_status

router = APIRouter(tags=["Officer & Observability"])


class HumanReviewItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    grievance_id: UUID
    review_reason: str
    reviewer_role: str | None = None
    reviewer_id: str | None = None
    decision: str
    reviewer_notes: str | None = None
    requested_at: datetime
    decided_at: datetime | None = None


class AuditLogItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    grievance_id: UUID | None = None
    actor_type: str
    actor_id: str | None = None
    action: str
    confidence: float | None = None
    policy_reason: str | None = None
    related_entity_type: str | None = None
    related_entity_id: str | None = None
    details: dict[str, Any] | None = None
    created_at: datetime


@router.get("/reviews", response_model=list[HumanReviewItem])
def list_human_reviews(
    decision: str | None = Query(default=None, max_length=40),
    db: Session = Depends(get_db),
) -> list[OperationalHumanReview]:
    try:
        stmt = select(OperationalHumanReview).order_by(OperationalHumanReview.requested_at.desc())
        if decision:
            stmt = stmt.where(OperationalHumanReview.decision == decision.strip().upper())
        return list(db.scalars(stmt).all())
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database error listing reviews.") from exc


@router.get("/audit-logs", response_model=list[AuditLogItem])
def list_audit_logs(
    grievance_id: UUID | None = Query(default=None),
    action: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[OperationalAuditLog]:
    try:
        stmt = select(OperationalAuditLog).order_by(OperationalAuditLog.created_at.desc())
        if grievance_id:
            stmt = stmt.where(OperationalAuditLog.grievance_id == grievance_id)
        if action:
            stmt = stmt.where(OperationalAuditLog.action.ilike(f"%{action.strip()}%"))
        return list(db.scalars(stmt.limit(limit)).all())
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database error listing audit logs.") from exc


@router.get("/observability/status")
def observability_status() -> dict[str, Any]:
    return get_observability_status()


@router.get("/observability/traces")
def observability_traces(limit: int = Query(default=25, ge=1, le=100)) -> list[dict[str, Any]]:
    return get_local_traces(limit=limit)
