from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RunWorkflowRequest(BaseModel):
    classification_confidence: float | None = Field(default=0.85, ge=0.0, le=1.0)
    missing_mandatory_fields: list[str] = Field(default_factory=list)


class ResumeWorkflowRequest(BaseModel):
    decision: str = Field(..., pattern="^(APPROVE|REJECT|MODIFY)$")
    reviewer_id: str | None = Field(default=None, max_length=100)
    reviewer_notes: str | None = Field(default=None, max_length=2000)
    override_department_id: str | None = Field(default=None, max_length=20)


class WorkflowRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    grievance_id: UUID
    status: str
    current_node: str | None = None
    checkpoint_version: int
    completed_nodes: list[str]
    state_json: dict[str, Any]
    errors: list[str]
    created_at: datetime
    updated_at: datetime
