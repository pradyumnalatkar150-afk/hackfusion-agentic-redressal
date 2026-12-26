from pydantic import BaseModel

from app.schemas.intake import TextIntakeResponse


class VoiceIntakeResponse(BaseModel):
    transcription: str
    detected_language: str | None = None
    transcription_provider: str
    transcription_status: str
    confidence: float | None = None
    audio_retained: bool = False
    intake: TextIntakeResponse | None = None
    auto_submitted: bool = False
