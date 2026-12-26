from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ExecuteActionRequest(BaseModel):
    grievance_id: UUID
    action_type: str = Field(
        ...,
        pattern="^(ASSIGN_DEPARTMENT|UPDATE_STATUS|CREATE_HUMAN_REVIEW|CREATE_SLA_ALERT|CREATE_NOTIFICATION|ASSOCIATE_INCIDENT|ESCALATE_GRIEVANCE)$",
    )
    idempotency_key: str = Field(..., min_length=4, max_length=128)
    payload: dict[str, Any] = Field(default_factory=dict)
    actor_type: str = Field(default="WORKFLOW_ORCHESTRATOR", max_length=40)
    actor_id: str | None = Field(default=None, max_length=100)
    workflow_run_id: UUID | None = None
    classification_confidence: float | None = Field(default=0.85, ge=0.0, le=1.0)
    human_approved: bool = False


class ActionExecutionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    idempotency_key: str
    grievance_id: UUID
    workflow_run_id: UUID | None = None
    action_type: str
    actor_type: str
    actor_id: str | None = None
    policy_decision: str
    authorization_result: str
    execution_status: str
    result_details: dict[str, Any] | None = None
    error_details: str | None = None
    idempotent_replay: bool = False
    created_at: datetime
    updated_at: datetime


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    grievance_id: UUID | None = None
    department_id: str | None = None
    channel: str
    recipient_demo: str
    subject: str | None = None
    payload_preview: str | None = None
    status: str
    is_simulated: bool
    created_at: datetime
