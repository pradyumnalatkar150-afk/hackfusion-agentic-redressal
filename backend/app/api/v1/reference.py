from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.reference import Department, GrievanceCategory
from app.schemas.reference import DepartmentResponse, GrievanceCategoryResponse

router = APIRouter(tags=["Reference Data"])


@router.get("/categories", response_model=list[GrievanceCategoryResponse])
def list_categories(db: Session = Depends(get_db)) -> list[GrievanceCategory]:
    try:
        stmt = select(GrievanceCategory).order_by(GrievanceCategory.category_id)
        return list(db.scalars(stmt).all())
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database error while fetching categories.") from exc


@router.get("/departments", response_model=list[DepartmentResponse])
def list_departments(db: Session = Depends(get_db)) -> list[Department]:
    try:
        stmt = select(Department).order_by(Department.department_id)
        return list(db.scalars(stmt).all())
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503, detail="Database error while fetching departments."
        ) from exc
