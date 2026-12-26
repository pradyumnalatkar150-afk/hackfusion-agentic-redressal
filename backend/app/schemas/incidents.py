from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DetectDuplicatesRequest(BaseModel):
    grievance_id: UUID
    auto_group: bool = True


class SignalScores(BaseModel):
    semantic_similarity: float
    location_score: float
    category_score: float
    time_proximity_score: float


class DuplicateCandidateResult(BaseModel):
    candidate_grievance_id: UUID
    candidate_reference_number: str
    existing_incident_id: UUID | None = None
    overall_score: float
    signal_scores: SignalScores
    decision: str  # "MATCH_ASSOCIATE" | "AMBIGUOUS_HUMAN_REVIEW" | "NO_MATCH"
    explanation: str


class DetectDuplicatesResponse(BaseModel):
    grievance_id: UUID
    reference_number: str
    decision: str  # "MATCH_ASSOCIATE" | "AMBIGUOUS_HUMAN_REVIEW" | "NO_MATCH"
    human_review_required: bool
    incident_id: UUID | None = None
    incident_code: str | None = None
    candidates: list[DuplicateCandidateResult] = []
    explanation: str


class IncidentMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    grievance_id: UUID
    grievance_reference_number: str
    linked_reason: str | None = None
    linked_at: datetime


class IncidentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_code: str
    title: str
    summary: str | None = None
    category_id: str | None = None
    department_id: str | None = None
    broad_location_taluka: str | None = None
    broad_location_locality: str | None = None
    status: str
    severity: str
    created_at: datetime
    updated_at: datetime
    member_count: int = 0
