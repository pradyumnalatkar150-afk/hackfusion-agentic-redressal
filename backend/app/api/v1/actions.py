from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.action import ActionExecution
from app.models.operational import Notification, OperationalGrievance
from app.schemas.actions import (
    ActionExecutionResponse,
    ExecuteActionRequest,
    NotificationResponse,
)
from app.services.action_executor import execute_action

router = APIRouter(tags=["Action Execution & Notifications"])


@router.post("/actions/execute", response_model=ActionExecutionResponse)
def execute_action_endpoint(
    payload: ExecuteActionRequest,
    db: Session = Depends(get_db),
) -> ActionExecutionResponse:
    try:
        record, replayed = execute_action(
            db,
            grievance_id=payload.grievance_id,
            action_type=payload.action_type,
            idempotency_key=payload.idempotency_key,
            payload=payload.payload,
            actor_type=payload.actor_type,
            actor_id=payload.actor_id,
            workflow_run_id=payload.workflow_run_id,
            classification_confidence=payload.classification_confidence,
            human_approved=payload.human_approved,
        )
        resp = ActionExecutionResponse.model_validate(record)
        resp.idempotent_replay = replayed
        return resp
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Database error executing action.") from exc


@router.get("/actions/{action_id}", response_model=ActionExecutionResponse)
def get_action_endpoint(
    action_id: UUID,
    db: Session = Depends(get_db),
) -> ActionExecution:
    try:
        record = db.get(ActionExecution, action_id)
        if record is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Action not found.")
        return record
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database error retrieving action.") from exc


@router.get("/grievances/{grievance_id}/actions", response_model=list[ActionExecutionResponse])
def list_grievance_actions(
    grievance_id: UUID,
    db: Session = Depends(get_db),
) -> list[ActionExecution]:
    try:
        if db.get(OperationalGrievance, grievance_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Grievance not found.")
        stmt = (
            select(ActionExecution)
            .where(ActionExecution.grievance_id == grievance_id)
            .order_by(ActionExecution.created_at.desc())
        )
        return list(db.scalars(stmt).all())
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database error listing grievance actions.") from exc


@router.get("/notifications", response_model=list[NotificationResponse])
def list_notifications(
    grievance_id: UUID | None = Query(default=None),
    channel: str | None = Query(default=None, max_length=50),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    db: Session = Depends(get_db),
) -> list[Notification]:
    try:
        stmt = select(Notification).order_by(Notification.created_at.desc())
        if grievance_id:
            stmt = stmt.where(Notification.grievance_id == grievance_id)
        if channel:
            stmt = stmt.where(Notification.channel == channel.strip().upper())
        if status_filter:
            stmt = stmt.where(Notification.status == status_filter.strip().lower())
        return list(db.scalars(stmt).all())
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database error listing notifications.") from exc


@router.get("/notifications/{notification_id}", response_model=NotificationResponse)
def get_notification(
    notification_id: UUID,
    db: Session = Depends(get_db),
) -> Notification:
    try:
        notif = db.get(Notification, notification_id)
        if notif is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found."
            )
        return notif
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database error retrieving notification.") from exc
