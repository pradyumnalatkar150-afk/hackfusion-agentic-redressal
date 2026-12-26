from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.operational import IncidentMember, OperationalIncident
from app.schemas.incidents import (
    DetectDuplicatesRequest,
    DetectDuplicatesResponse,
    IncidentMemberResponse,
    IncidentResponse,
)
from app.services.duplicate_service import detect_and_group_duplicates
from app.services.embedding_providers import EmbeddingProviderError

router = APIRouter(prefix="/incidents", tags=["Incidents"])


@router.post("/detect-duplicates", response_model=DetectDuplicatesResponse)
def detect_duplicates_endpoint(
    payload: DetectDuplicatesRequest,
    db: Session = Depends(get_db),
) -> DetectDuplicatesResponse:
    try:
        return detect_and_group_duplicates(
            db,
            grievance_id=payload.grievance_id,
            auto_group=payload.auto_group,
        )
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except EmbeddingProviderError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Database error during duplicate detection.",
        ) from exc


@router.get("/{incident_id}", response_model=IncidentResponse)
def get_incident(
    incident_id: UUID,
    db: Session = Depends(get_db),
) -> IncidentResponse:
    try:
        incident = db.get(OperationalIncident, incident_id)
        if incident is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Incident not found.",
            )
        count = int(
            db.scalar(
                select(func.count())
                .select_from(IncidentMember)
                .where(IncidentMember.incident_id == incident_id)
            )
            or 0
        )
        return IncidentResponse(
            id=incident.id,
            incident_code=incident.incident_code,
            title=incident.title,
            summary=incident.summary,
            category_id=incident.category_id,
            department_id=incident.department_id,
            broad_location_taluka=incident.broad_location_taluka,
            broad_location_locality=incident.broad_location_locality,
            status=incident.status,
            severity=incident.severity,
            created_at=incident.created_at,
            updated_at=incident.updated_at,
            member_count=count,
        )
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database error while retrieving incident.",
        ) from exc


@router.get("/{incident_id}/members", response_model=list[IncidentMemberResponse])
def get_incident_members(
    incident_id: UUID,
    db: Session = Depends(get_db),
) -> list[IncidentMember]:
    try:
        incident = db.get(OperationalIncident, incident_id)
        if incident is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Incident not found.",
            )
        stmt = (
            select(IncidentMember)
            .where(IncidentMember.incident_id == incident_id)
            .order_by(IncidentMember.linked_at.asc())
        )
        return list(db.scalars(stmt).all())
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database error while retrieving incident members.",
        ) from exc
