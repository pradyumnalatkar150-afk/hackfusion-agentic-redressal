from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DraftCreateRequest(BaseModel):
    """Request schema for creating a draft.

    Client-supplied category labels or sensitivity flags are intentionally not accepted;
    the category master in PostgreSQL is the single source of truth.
    """

    complaint_text: str | None = Field(default=None, max_length=5000)
    category_id: str | None = Field(default=None, max_length=20)
    department_id: str | None = Field(default=None, max_length=20)
    broad_location_taluka: str | None = Field(default=None, max_length=100)
    broad_location_locality: str | None = Field(default=None, max_length=150)
    idempotency_key: str | None = Field(default=None, max_length=128)


class DraftUpdateRequest(BaseModel):
    complaint_text: str | None = Field(default=None, max_length=5000)
    category_id: str | None = Field(default=None, max_length=20)
    department_id: str | None = Field(default=None, max_length=20)
    broad_location_taluka: str | None = Field(default=None, max_length=100)
    broad_location_locality: str | None = Field(default=None, max_length=150)


class DraftResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    complaint_text: str | None = None
    category_id: str | None = None
    department_id: str | None = None
    broad_location_taluka: str | None = None
    broad_location_locality: str | None = None
    is_submitted: bool
    submitted_grievance_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class ConfirmDraftResponse(BaseModel):
    grievance_id: UUID
    reference_number: str
    status: str
    idempotent_replay: bool = False


class OperationalGrievanceResponse(BaseModel):
    """Citizen-facing grievance response.

    Never exposes internal reviewer notes or unnecessary personal identifiers.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    reference_number: str
    complaint_text: str
    category_id: str
    department_id: str
    broad_location_taluka: str
    broad_location_locality: str
    status: str
    priority: str
    sla_days: int
    sla_due_at: datetime | None = None
    sensitive: bool
    identity_hiding: bool
    resolution_text: str | None = None
    submitted_at: datetime
    created_at: datetime
    updated_at: datetime


class OperationalGrievancePage(BaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int
    items: list[OperationalGrievanceResponse]


class StatusHistoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    grievance_id: UUID
    from_status: str | None = None
    to_status: str
    changed_by_actor_type: str
    reason: str | None = None
    created_at: datetime
