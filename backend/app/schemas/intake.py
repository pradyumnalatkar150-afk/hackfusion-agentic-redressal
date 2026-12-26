from uuid import UUID

from pydantic import BaseModel, Field

from app.services.policy_engine import PolicyDecision


class TextIntakeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000)
    source: str = Field(default="text", pattern="^(text|voice_transcript)$")
    draft_id: UUID | None = None


class LLMExtractionResult(BaseModel):
    """Validated structured output expected from Gemini.

    Intentionally excludes `sensitive`, `identity_hiding`, and `ai_auto_close_allowed`
    so the LLM can never control policy flags.
    """

    original_text: str
    detected_language: str | None = None
    normalized_description: str | None = None
    suggested_category_id: str | None = None
    suggested_location: str | None = None
    suggested_urgency: str | None = None
    missing_information: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    classification_confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class TextIntakeResponse(BaseModel):
    original_text: str
    detected_language: str | None = None
    normalized_description: str | None = None
    suggested_category_id: str | None = None
    suggested_location: str | None = None
    suggested_urgency: str | None = None
    missing_information: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    classification_confidence: float | None = None

    # Derived strictly from PostgreSQL category master (never from LLM output)
    sensitive: bool = False
    identity_hiding: bool = False
    human_review_required: bool = True

    # Deterministic policy decisions
    route_policy: PolicyDecision
    resolve_policy: PolicyDecision

    redacted_pii_types: list[str] = Field(default_factory=list)
    draft_id: UUID | None = None
    source: str = "text"
    auto_submitted: bool = False
