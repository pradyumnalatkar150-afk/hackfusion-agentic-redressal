from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SLAAssessmentResponse(BaseModel):
    grievance_id: UUID
    reference_number: str
    sla_days: int | None = None
    sla_deadline: datetime | None = None
    sla_state: str  # "ACTIVE" | "APPROACHING_DEADLINE" | "BREACHED" | "RESOLVED" | "CLOSED" | "UNKNOWN_SLA"
    hours_remaining: float | None = None
    age_hours: float | None = None
    # Transparent rule-based score (0.0-1.0), NOT a statistically calibrated probability
    risk_score: float = Field(..., ge=0.0, le=1.0)
    risk_score_type: str = "rule_based_score"
    risk_level: str  # "LOW" | "MEDIUM" | "HIGH" | "CRITICAL"
    predicted_breach: bool
    contributing_factors: list[str] = Field(default_factory=list)
    recommended_intervention: str
    model_version: str = "sla-rules-v1.0"
    historical_sample_size: int = 0
    historical_breach_rate: float | None = None


class SLAAlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    grievance_id: UUID
    sla_deadline: datetime
    predicted_breach_risk: str
    alert_status: str
    created_at: datetime
    updated_at: datetime


class AcknowledgeAlertRequest(BaseModel):
    reviewer_id: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=1000)


class SLAOverviewResponse(BaseModel):
    total_operational: int
    active: int
    approaching_deadline: int
    breached: int
    resolved_or_closed: int
    unknown_sla: int
    open_alerts: int
    acknowledged_alerts: int
    risk_breakdown: dict[str, int]
    model_version: str = "sla-rules-v1.0"


class DepartmentPerformanceItem(BaseModel):
    department_id: str
    total_historical: int
    resolved_with_dates: int
    avg_resolution_days: float | None = None
    breach_count: int
    breach_rate: float | None = None
    sufficient_sample: bool
    note: str | None = None
