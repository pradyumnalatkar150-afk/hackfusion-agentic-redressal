"""Part 3 governance schema: users (RBAC), citizen_disputes, workflow_outbox.

Revision ID: 20261228_0007
Revises: 20261228_0006
Create Date: 2026-12-28 21:25:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261228_0007"
down_revision: Union[str, None] = "20261228_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=150), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=30), nullable=False, server_default="citizen"),
        sa.Column("department_id", sa.String(length=20), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('citizen', 'officer', 'supervisor', 'admin')",
            name="ck_users_role",
        ),
        sa.ForeignKeyConstraint(["department_id"], ["departments.department_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    op.create_index("ix_users_department_id", "users", ["department_id"])
    op.create_index("ix_users_email", "users", ["email"])
    op.create_index("ix_users_role", "users", ["role"])

    op.create_table(
        "citizen_disputes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("grievance_id", sa.Uuid(), nullable=False),
        sa.Column("outcome", sa.String(length=30), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("actor_id", sa.String(length=100), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('CONFIRMED_CLOSED', 'DISPUTED_REOPENED')",
            name="ck_citizen_disputes_outcome",
        ),
        sa.ForeignKeyConstraint(["grievance_id"], ["operational_grievances.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_citizen_disputes_grievance_id", "citizen_disputes", ["grievance_id"])
    op.create_index("ix_citizen_disputes_outcome", "citizen_disputes", ["outcome"])

    op.create_table(
        "workflow_outbox",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("grievance_id", sa.Uuid(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="PENDING"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'SUCCEEDED', 'FAILED')",
            name="ck_workflow_outbox_status",
        ),
        sa.ForeignKeyConstraint(["grievance_id"], ["operational_grievances.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index("ix_workflow_outbox_event_type", "workflow_outbox", ["event_type"])
    op.create_index("ix_workflow_outbox_grievance_id", "workflow_outbox", ["grievance_id"])
    op.create_index("ix_workflow_outbox_idempotency_key", "workflow_outbox", ["idempotency_key"])
    op.create_index("ix_workflow_outbox_status", "workflow_outbox", ["status"])


def downgrade() -> None:
    op.drop_table("workflow_outbox")
    op.drop_table("citizen_disputes")
    op.drop_table("users")
