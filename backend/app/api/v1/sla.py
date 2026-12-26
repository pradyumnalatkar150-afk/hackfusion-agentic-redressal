from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.operational import OperationalGrievance
from app.schemas.sla import (
    AcknowledgeAlertRequest,
    DepartmentPerformanceItem,
    SLAAlertResponse,
    SLAAssessmentResponse,
    SLAOverviewResponse,
)
from app.services.sla_service import (
    acknowledge_alert,
    assess_grievance_sla,
    get_department_performance,
    get_sla_overview,
)

router = APIRouter(prefix="/sla", tags=["SLA Intelligence"])


@router.get("/overview", response_model=SLAOverviewResponse)
def sla_overview(db: Session = Depends(get_db)) -> SLAOverviewResponse:
    try:
        return get_sla_overview(db)
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database error computing SLA overview.") from exc


@router.get("/at-risk", response_model=list[SLAAssessmentResponse])
def sla_at_risk(
    min_risk: str = Query(default="MEDIUM", pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$"),
    db: Session = Depends(get_db),
) -> list[SLAAssessmentResponse]:
    rank = {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "CRITICAL": 3}
    min_rank = rank[min_risk]
    try:
        grievances = list(db.scalars(select(OperationalGrievance)).all())
        assessments = [assess_grievance_sla(db, g) for g in grievances]
        filtered = [a for a in assessments if rank.get(a.risk_level, 0) >= min_rank]
        filtered.sort(key=lambda a: a.risk_score, reverse=True)
        return filtered
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database error fetching at-risk SLAs.") from exc


@router.get("/grievances/{grievance_id}", response_model=SLAAssessmentResponse)
def sla_for_grievance(
    grievance_id: UUID,
    db: Session = Depends(get_db),
) -> SLAAssessmentResponse:
    try:
        grievance = db.get(OperationalGrievance, grievance_id)
        if grievance is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Grievance not found.")
        return assess_grievance_sla(db, grievance)
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database error assessing grievance SLA.") from exc


@router.get("/department-performance", response_model=list[DepartmentPerformanceItem])
def sla_department_performance(db: Session = Depends(get_db)) -> list[DepartmentPerformanceItem]:
    try:
        return get_department_performance(db)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503, detail="Database error computing department performance."
        ) from exc


@router.post("/alerts/{alert_id}/acknowledge", response_model=SLAAlertResponse)
def acknowledge_sla_alert(
    alert_id: UUID,
    payload: AcknowledgeAlertRequest,
    db: Session = Depends(get_db),
) -> SLAAlertResponse:
    try:
        return acknowledge_alert(
            db,
            alert_id=alert_id,
            reviewer_id=payload.reviewer_id,
            notes=payload.notes,
        )
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Database error acknowledging alert.") from exc
