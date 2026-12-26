import math

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.grievance import Grievance
from app.schemas.grievance_history import HistoricalGrievancePage

router = APIRouter(tags=["Grievance History"])


@router.get("/grievances/history", response_model=HistoricalGrievancePage)
def list_historical_grievances(
    page: int = Query(default=1, ge=1, description="1-indexed page number"),
    page_size: int = Query(default=20, ge=1, le=100, description="Items per page (max 100)"),
    category_id: str | None = Query(default=None, max_length=20),
    department_id: str | None = Query(default=None, max_length=20),
    status: str | None = Query(default=None, max_length=50),
    db: Session = Depends(get_db),
) -> HistoricalGrievancePage:
    try:
        filters = []
        if category_id:
            filters.append(Grievance.category_id == category_id.strip())
        if department_id:
            filters.append(Grievance.department_id == department_id.strip())
        if status:
            filters.append(func.lower(Grievance.status) == status.strip().lower())

        count_stmt = select(func.count()).select_from(Grievance)
        data_stmt = select(Grievance).order_by(Grievance.submission_date.desc(), Grievance.grievance_id)
        if filters:
            count_stmt = count_stmt.where(*filters)
            data_stmt = data_stmt.where(*filters)

        total = int(db.scalar(count_stmt) or 0)
        offset = (page - 1) * page_size
        items = list(db.scalars(data_stmt.offset(offset).limit(page_size)).all())
        total_pages = math.ceil(total / page_size) if total > 0 else 0

        return HistoricalGrievancePage(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
            items=items,
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database error while fetching historical grievances.",
        ) from exc
