from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.connection import get_db
from app.services.demo_service import (
    get_demo_run,
    list_demo_runs,
    list_scenarios,
    reset_demo_data,
    run_demo_scenario,
)

router = APIRouter(prefix="/demo", tags=["Judge Demo Mode"])


@router.get("/scenarios")
def get_demo_scenarios() -> list[dict[str, str]]:
    return list_scenarios()


@router.post("/scenarios/{scenario_id}/run")
def execute_demo_scenario(
    scenario_id: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return run_demo_scenario(db, scenario_id)
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        detail = f"Database error running demo scenario: {exc}" if settings.DEBUG else "Database error running demo scenario."
        raise HTTPException(status_code=503, detail=detail) from exc


@router.post("/reset")
def reset_demo(db: Session = Depends(get_db)) -> dict[str, int]:
    try:
        return reset_demo_data(db)
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Database error resetting demo data.") from exc


@router.get("/runs")
def get_all_demo_runs() -> list[dict[str, Any]]:
    return list_demo_runs()


@router.get("/runs/{run_id}")
def get_single_demo_run(run_id: str) -> dict[str, Any]:
    item = get_demo_run(run_id)
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Demo run not found.")
    return item
