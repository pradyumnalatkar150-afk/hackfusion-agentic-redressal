from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.rag import RAGSearchRequest, RAGSearchResponse
from app.services.embedding_providers import EmbeddingProviderError
from app.services.rag_service import search_similar_historical_cases

router = APIRouter(prefix="/rag", tags=["RAG Evidence"])


@router.post("/search", response_model=RAGSearchResponse)
def rag_search(
    payload: RAGSearchRequest,
    db: Session = Depends(get_db),
) -> RAGSearchResponse:
    try:
        return search_similar_historical_cases(
            db,
            query=payload.query,
            category_id=payload.category_id,
            department_id=payload.department_id,
            broad_location_taluka=payload.broad_location_taluka,
            top_k=payload.top_k,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except EmbeddingProviderError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail="Database error during RAG evidence retrieval.",
        ) from exc
