from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.intake import TextIntakeRequest, TextIntakeResponse
from app.services.intake_service import IntakeProviderError, process_text_intake

router = APIRouter(prefix="/intake", tags=["Multilingual Intake"])


@router.post("/text", response_model=TextIntakeResponse)
def intake_text_complaint(
    payload: TextIntakeRequest,
    db: Session = Depends(get_db),
) -> TextIntakeResponse:
    try:
        return process_text_intake(
            db,
            original_text=payload.text,
            source=payload.source,
            draft_id=payload.draft_id,
        )
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except LookupError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except IntakeProviderError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Database error during intake.") from exc
