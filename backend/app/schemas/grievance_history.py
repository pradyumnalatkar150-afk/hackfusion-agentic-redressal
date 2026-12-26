from datetime import date

from pydantic import BaseModel, ConfigDict


class HistoricalGrievanceItem(BaseModel):
    """Citizen-safe projection of imported historical grievances.

    Omits internal/identity-related fields unnecessary for public reporting.
    """

    model_config = ConfigDict(from_attributes=True)

    grievance_id: str
    complaint_text: str
    category_id: str
    category: str
    subcategory: str
    department_id: str
    broad_location_taluka: str
    broad_location_locality: str
    submission_date: date
    resolution_date: date | None = None
    status: str
    priority: str
    sla_days: int
    resolution_actor: str
    ai_auto_closed: bool


class HistoricalGrievancePage(BaseModel):
    page: int
    page_size: int
    total: int
    total_pages: int
    items: list[HistoricalGrievanceItem]
