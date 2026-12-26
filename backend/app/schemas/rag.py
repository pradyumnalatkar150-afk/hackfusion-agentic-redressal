from datetime import date

from pydantic import BaseModel, Field


class RAGSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=5000)
    category_id: str | None = Field(default=None, max_length=20)
    department_id: str | None = Field(default=None, max_length=20)
    broad_location_taluka: str | None = Field(default=None, max_length=100)
    top_k: int | None = Field(default=None, ge=1, le=20)


class RetrievedHistoricalCase(BaseModel):
    """Data-minimized historical evidence case (no unnecessary identity/contact data)."""

    grievance_id: str
    similarity_score: float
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
    resolution_text: str | None = None
    citizen_feedback: str | None = None
    priority: str
    resolution_actor: str


class EvidenceSummary(BaseModel):
    """Clearly separates factual historical records from non-authoritative guidance."""

    historical_facts: list[str] = Field(default_factory=list)
    non_authoritative_note: str
    weak_evidence_warning: str | None = None


class RAGSearchResponse(BaseModel):
    query: str
    retrieved_cases: list[RetrievedHistoricalCase] = Field(default_factory=list)
    similarity_scores: dict[str, float] = Field(default_factory=dict)
    source_grievance_ids: list[str] = Field(default_factory=list)
    evidence_summary: EvidenceSummary
    retrieval_quality: str  # "STRONG" | "MODERATE" | "WEAK" | "NONE"
    # RAG can NEVER independently authorize automatic closure
    authorizes_auto_closure: bool = False
