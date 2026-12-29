"""Part 1 data foundation: add default_assignee, embedding provenance, and optional non-official fields.

Revision ID: 20261228_0006
Revises: 20261225_0005
Create Date: 2026-12-28 21:10:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261228_0006"
down_revision: Union[str, None] = "20261225_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "grievance_categories",
        sa.Column("default_assignee", sa.String(length=150), nullable=True),
    )
    op.alter_column(
        "departments",
        "is_real_contact",
        existing_type=sa.Boolean(),
        nullable=True,
    )
    op.alter_column(
        "grievances",
        "data_origin",
        existing_type=sa.String(length=50),
        nullable=True,
    )
    op.add_column(
        "grievance_embeddings",
        sa.Column("model_version", sa.String(length=50), nullable=True),
    )
    op.add_column(
        "grievance_embeddings",
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("grievance_embeddings", "generated_at")
    op.drop_column("grievance_embeddings", "model_version")
    op.alter_column(
        "grievances",
        "data_origin",
        existing_type=sa.String(length=50),
        nullable=False,
    )
    op.alter_column(
        "departments",
        "is_real_contact",
        existing_type=sa.Boolean(),
        nullable=False,
    )
    op.drop_column("grievance_categories", "default_assignee")
