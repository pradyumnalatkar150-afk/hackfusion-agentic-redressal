"""Add pgvector grievance_embeddings table for RAG and duplicate detection.

Revision ID: 20261225_0003
Revises: 20261225_0002
Create Date: 2026-12-25 22:51:00.000000
"""

from typing import Sequence, Union

from alembic import op
from pgvector.sqlalchemy import Vector
import sqlalchemy as sa


revision: str = "20261225_0003"
down_revision: Union[str, None] = "20261225_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    has_pgvector = bool(
        bind.execute(
            sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        ).scalar()
    )
    if has_pgvector:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        embedding_type: sa.types.TypeEngine = Vector(768)
    else:
        embedding_type = sa.JSON()

    op.create_table(
        "grievance_embeddings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_type", sa.String(length=20), nullable=False),
        sa.Column("source_id", sa.String(length=40), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("embedding_model", sa.String(length=100), nullable=False),
        sa.Column("embedding_dimensions", sa.Integer(), nullable=False, server_default="768"),
        sa.Column("embedding", embedding_type, nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "source_type IN ('historical', 'operational')",
            name="ck_grievance_embedding_source_type",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_type",
            "source_id",
            "embedding_model",
            name="uq_grievance_embedding_source_model",
        ),
    )
    op.create_index("ix_grievance_embeddings_content_hash", "grievance_embeddings", ["content_hash"])
    op.create_index("ix_grievance_embeddings_embedding_model", "grievance_embeddings", ["embedding_model"])
    op.create_index("ix_grievance_embeddings_source_id", "grievance_embeddings", ["source_id"])
    op.create_index("ix_grievance_embeddings_source_type", "grievance_embeddings", ["source_type"])


def downgrade() -> None:
    op.drop_table("grievance_embeddings")
