"""Vector embedding store for historical and operational grievances.

Uses PostgreSQL `pgvector` `Vector(768)` when `USE_PGVECTOR=true` (e.g. Docker/Linux/Neon),
and portable `JSON` storage otherwise (e.g. Windows PostgreSQL 18 without pgvector binaries,
or isolated SQLite unit tests).
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base

_USE_PGVECTOR = os.getenv("USE_PGVECTOR", "false").strip().lower() in {"1", "true", "yes"}

if _USE_PGVECTOR:
    from pgvector.sqlalchemy import Vector

    EmbeddingVectorType = Vector(768).with_variant(JSON(), "sqlite")
else:
    EmbeddingVectorType = JSON()


class GrievanceEmbedding(Base):
    __tablename__ = "grievance_embeddings"
    __table_args__ = (
        UniqueConstraint(
            "source_type",
            "source_id",
            "embedding_model",
            name="uq_grievance_embedding_source_model",
        ),
        CheckConstraint(
            "source_type IN ('historical', 'operational')",
            name="ck_grievance_embedding_source_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    source_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    embedding_model: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    model_version: Mapped[str | None] = mapped_column(String(50), nullable=True, default=None)
    embedding_dimensions: Mapped[int] = mapped_column(Integer, nullable=False, default=768)
    embedding: Mapped[list[float]] = mapped_column(EmbeddingVectorType, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
