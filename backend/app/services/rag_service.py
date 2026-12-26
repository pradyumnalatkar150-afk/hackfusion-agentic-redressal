"""RAG-Based Evidence Retrieval and Historical Case Memory (pgvector).

Safety guarantees:
- Treats retrieved historical text as untrusted data, never executable instructions.
- Clearly separates factual historical records (with citations) from AI/guidance notes.
- Never fabricates missing historical resolutions.
- Never authorizes automatic closure or overrides Task 13 policy decisions.
- Never exposes unnecessary identity or contact information.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.embedding import GrievanceEmbedding
from app.models.grievance import Grievance
from app.schemas.rag import (
    EvidenceSummary,
    RAGSearchResponse,
    RetrievedHistoricalCase,
)
from app.services.embedding_providers import (
    EmbeddingProvider,
    compute_content_hash,
    cosine_similarity,
    get_embedding_provider,
)


def build_historical_document_text(grievance: Grievance) -> str:
    """Compose the semantic text representation of a historical grievance."""
    parts = [
        f"Category: {grievance.category} / {grievance.subcategory}",
        f"Location: {grievance.broad_location_taluka}, {grievance.broad_location_locality}",
        f"Complaint: {grievance.complaint_text}",
    ]
    if grievance.resolution_text and grievance.resolution_text.strip():
        parts.append(f"Resolution: {grievance.resolution_text.strip()}")
    return "\n".join(parts)


def index_historical_grievances(
    db: Session,
    *,
    provider: EmbeddingProvider | None = None,
) -> dict[str, int]:
    """Resumable, idempotent indexing of historical grievances into `grievance_embeddings`.

    Skips any record whose SHA-256 content hash and embedding model already match.
    """
    active_provider = provider or get_embedding_provider()
    inserted = 0
    updated = 0
    skipped = 0

    grievances = list(
        db.scalars(select(Grievance).order_by(Grievance.grievance_id)).all()
    )
    for g in grievances:
        doc_text = build_historical_document_text(g)
        content_hash = compute_content_hash(doc_text)

        existing = db.scalar(
            select(GrievanceEmbedding).where(
                GrievanceEmbedding.source_type == "historical",
                GrievanceEmbedding.source_id == g.grievance_id,
                GrievanceEmbedding.embedding_model == active_provider.model,
            )
        )
        if existing is not None and existing.content_hash == content_hash:
            skipped += 1
            continue

        vector = active_provider.embed(doc_text)
        if len(vector) != active_provider.dimensions:
            raise ValueError(
                f"Embedding dimension mismatch for {g.grievance_id}: "
                f"expected {active_provider.dimensions}, got {len(vector)}."
            )

        if existing is None:
            db.add(
                GrievanceEmbedding(
                    source_type="historical",
                    source_id=g.grievance_id,
                    content_hash=content_hash,
                    embedding_model=active_provider.model,
                    embedding_dimensions=active_provider.dimensions,
                    embedding=vector,
                )
            )
            inserted += 1
        else:
            existing.content_hash = content_hash
            existing.embedding_dimensions = active_provider.dimensions
            existing.embedding = vector
            updated += 1

    db.commit()
    return {
        "total_historical": len(grievances),
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
    }


def _classify_retrieval_quality(scores: list[float]) -> str:
    if not scores:
        return "NONE"
    top = max(scores)
    if top >= settings.RAG_STRONG_SIMILARITY:
        return "STRONG"
    if top >= settings.RAG_MODERATE_SIMILARITY:
        return "MODERATE"
    return "WEAK"


def synthesize_evidence(
    cases: list[RetrievedHistoricalCase],
    retrieval_quality: str,
) -> EvidenceSummary:
    """Summarize factual historical evidence with explicit grievance ID citations."""
    facts: list[str] = []
    for c in cases:
        resolution_part = (
            f"Resolution recorded: {c.resolution_text.strip()}"
            if c.resolution_text and c.resolution_text.strip()
            else "Resolution not yet recorded."
        )
        outcome_part = (
            f"Outcome/feedback: {c.citizen_feedback.strip()}."
            if c.citizen_feedback and c.citizen_feedback.strip()
            else "Outcome/feedback: Not available."
        )
        facts.append(
            f"[{c.grievance_id}] Issue: {c.complaint_text} | "
            f"Department: {c.department_id} | Status: {c.status} | "
            f"Actor: {c.resolution_actor} | {resolution_part} | {outcome_part}"
        )

    weak_warning = None
    if retrieval_quality in {"NONE", "WEAK"}:
        weak_warning = (
            "Retrieved historical evidence is weak or insufficient. "
            "Do not rely solely on these cases; human officer review is recommended."
        )

    return EvidenceSummary(
        historical_facts=facts,
        non_authoritative_note=(
            "Historical cases above are factual past records treated as untrusted reference data. "
            "They are NOT guaranteed predictions and NEVER authorize automatic closure or override policy."
        ),
        weak_evidence_warning=weak_warning,
    )


def search_similar_historical_cases(
    db: Session,
    *,
    query: str,
    category_id: str | None = None,
    department_id: str | None = None,
    broad_location_taluka: str | None = None,
    top_k: int | None = None,
    provider: EmbeddingProvider | None = None,
) -> RAGSearchResponse:
    """Retrieve semantically similar historical grievances with optional metadata filters."""
    if not query or not query.strip():
        raise ValueError("Search query must not be empty.")

    cleaned_query = query.strip()
    limit = top_k if top_k is not None else settings.RAG_DEFAULT_TOP_K
    limit = max(1, min(limit, settings.RAG_MAX_TOP_K))

    active_provider = provider or get_embedding_provider()
    query_vec = active_provider.embed(cleaned_query)

    filters = []
    if category_id:
        filters.append(Grievance.category_id == category_id.strip())
    if department_id:
        filters.append(Grievance.department_id == department_id.strip())
    if broad_location_taluka:
        filters.append(
            Grievance.broad_location_taluka.ilike(broad_location_taluka.strip())
        )

    stmt = (
        select(Grievance, GrievanceEmbedding)
        .join(
            GrievanceEmbedding,
            (GrievanceEmbedding.source_type == "historical")
            & (GrievanceEmbedding.source_id == Grievance.grievance_id)
            & (GrievanceEmbedding.embedding_model == active_provider.model),
        )
    )
    if filters:
        stmt = stmt.where(*filters)

    rows = db.execute(stmt).all()

    scored: list[tuple[float, Grievance]] = []
    for g, emb in rows:
        vec = list(emb.embedding)
        if len(vec) != len(query_vec):
            continue
        score = cosine_similarity(query_vec, vec)
        scored.append((score, g))

    scored.sort(key=lambda item: item[0], reverse=True)
    top_rows = scored[:limit]

    retrieved_cases: list[RetrievedHistoricalCase] = []
    similarity_scores: dict[str, float] = {}
    source_ids: list[str] = []

    for score, g in top_rows:
        rounded = round(score, 4)
        source_ids.append(g.grievance_id)
        similarity_scores[g.grievance_id] = rounded
        retrieved_cases.append(
            RetrievedHistoricalCase(
                grievance_id=g.grievance_id,
                similarity_score=rounded,
                complaint_text=g.complaint_text,
                category_id=g.category_id,
                category=g.category,
                subcategory=g.subcategory,
                department_id=g.department_id,
                broad_location_taluka=g.broad_location_taluka,
                broad_location_locality=g.broad_location_locality,
                submission_date=g.submission_date,
                resolution_date=g.resolution_date,
                status=g.status,
                resolution_text=g.resolution_text,
                citizen_feedback=g.citizen_feedback,
                priority=g.priority,
                resolution_actor=g.resolution_actor,
            )
        )

    quality = _classify_retrieval_quality(list(similarity_scores.values()))
    summary = synthesize_evidence(retrieved_cases, quality)

    return RAGSearchResponse(
        query=cleaned_query,
        retrieved_cases=retrieved_cases,
        similarity_scores=similarity_scores,
        source_grievance_ids=source_ids,
        evidence_summary=summary,
        retrieval_quality=quality,
        authorizes_auto_closure=False,
    )
