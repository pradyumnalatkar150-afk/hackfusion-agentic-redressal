from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    status: str
    database: str | None = None
    version: str | None = None


class DepartmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    department_id: str
    department_name: str
    service_scope: str
    jurisdiction_type: str
    jurisdiction_mapping: str
    contact_channel: str
    is_real_contact: bool | None = None


class GrievanceCategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    category_id: str
    category: str
    subcategory: str
    department_id: str
    responsible_department_id: str | None = None
    default_assignee: str | None = None
    default_priority: str
    sla_days: int
    sensitive: bool
    identity_hiding: bool
    ai_auto_close_allowed: bool
    auto_resolution_allowed: bool | None = None
    human_review_required: bool


class MetricsResponse(BaseModel):
    total_departments: int
    total_categories: int
    total_historical_grievances: int
    by_status: dict[str, int]
    by_priority: dict[str, int]
    by_department: dict[str, int]
    by_category: dict[str, int]
    sensitive_count: int
    non_sensitive_count: int
