from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.grievance import Grievance
from app.models.reference import Department, GrievanceCategory
from app.schemas.reference import MetricsResponse

router = APIRouter(tags=["Metrics"])


@router.get("/metrics", response_model=MetricsResponse)
def get_metrics(db: Session = Depends(get_db)) -> MetricsResponse:
    try:
        total_departments = int(db.scalar(select(func.count()).select_from(Department)) or 0)
        total_categories = int(db.scalar(select(func.count()).select_from(GrievanceCategory)) or 0)
        total_grievances = int(db.scalar(select(func.count()).select_from(Grievance)) or 0)

        by_status = {
            str(k): int(v)
            for k, v in db.execute(
                select(Grievance.status, func.count()).group_by(Grievance.status)
            ).all()
        }
        by_priority = {
            str(k): int(v)
            for k, v in db.execute(
                select(Grievance.priority, func.count()).group_by(Grievance.priority)
            ).all()
        }
        by_department = {
            str(k): int(v)
            for k, v in db.execute(
                select(Grievance.department_id, func.count()).group_by(Grievance.department_id)
            ).all()
        }
        by_category = {
            str(k): int(v)
            for k, v in db.execute(
                select(Grievance.category_id, func.count()).group_by(Grievance.category_id)
            ).all()
        }
        sensitive_count = int(
            db.scalar(
                select(func.count()).select_from(Grievance).where(Grievance.sensitive.is_(True))
            )
            or 0
        )

        return MetricsResponse(
            total_departments=total_departments,
            total_categories=total_categories,
            total_historical_grievances=total_grievances,
            by_status=by_status,
            by_priority=by_priority,
            by_department=by_department,
            by_category=by_category,
            sensitive_count=sensitive_count,
            non_sensitive_count=max(0, total_grievances - sensitive_count),
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database error while computing metrics.",
        ) from exc
