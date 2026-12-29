from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agents.grievance_workflow import resume_grievance_workflow, run_grievance_workflow
from app.core.config import settings
from app.database.connection import get_db
from app.models.workflow import WorkflowRun
from app.schemas.workflows import (
    ResumeWorkflowRequest,
    RunWorkflowRequest,
    WorkflowRunResponse,
)

router = APIRouter(prefix="/workflows", tags=["Agentic Workflows"])


@router.post("/grievances/{grievance_id}/run", response_model=WorkflowRunResponse)
def start_workflow(
    grievance_id: UUID,
    payload: RunWorkflowRequest,
    db: Session = Depends(get_db),
) -> WorkflowRun:
    try:
        return run_grievance_workflow(
            db,
            grievance_id=grievance_id,
            classification_confidence=payload.classification_confidence,
            missing_mandatory_fields=payload.missing_mandatory_fields,
        )
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        detail = f"Database error running workflow: {exc}" if settings.DEBUG else "Database error running workflow."
        raise HTTPException(status_code=503, detail=detail) from exc


@router.get("/{run_id}", response_model=WorkflowRunResponse)
def get_workflow_run(
    run_id: UUID,
    db: Session = Depends(get_db),
) -> WorkflowRun:
    try:
        run = db.get(WorkflowRun, run_id)
        if run is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow run not found.")
        return run
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database error fetching workflow run.") from exc


@router.post("/{run_id}/resume", response_model=WorkflowRunResponse)
def resume_workflow(
    run_id: UUID,
    payload: ResumeWorkflowRequest,
    db: Session = Depends(get_db),
) -> WorkflowRun:
    try:
        return resume_grievance_workflow(
            db,
            run_id=run_id,
            decision=payload.decision,
            reviewer_id=payload.reviewer_id,
            reviewer_notes=payload.reviewer_notes,
            override_department_id=payload.override_department_id,
        )
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        detail = f"Database error resuming workflow: {exc}" if settings.DEBUG else "Database error resuming workflow."
        raise HTTPException(status_code=503, detail=detail) from exc
