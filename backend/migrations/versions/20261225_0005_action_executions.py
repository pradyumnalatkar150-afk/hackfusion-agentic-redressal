"""Add action_executions table for controlled autonomous action execution.

Revision ID: 20261225_0005
Revises: 20261225_0004
Create Date: 2026-12-25 23:23:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261225_0005"
down_revision: Union[str, None] = "20261225_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "action_executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("grievance_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_run_id", sa.Uuid(), nullable=True),
        sa.Column("action_type", sa.String(length=50), nullable=False),
        sa.Column("actor_type", sa.String(length=40), nullable=False, server_default="SYSTEM"),
        sa.Column("actor_id", sa.String(length=100), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("policy_decision", sa.String(length=30), nullable=False),
        sa.Column("authorization_result", sa.String(length=30), nullable=False),
        sa.Column("execution_status", sa.String(length=30), nullable=False),
        sa.Column("result_details", sa.JSON(), nullable=True),
        sa.Column("error_details", sa.Text(), nullable=True),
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
            "action_type IN ("
            "'ASSIGN_DEPARTMENT', 'UPDATE_STATUS', 'CREATE_HUMAN_REVIEW', "
            "'CREATE_SLA_ALERT', 'CREATE_NOTIFICATION', 'ASSOCIATE_INCIDENT', "
            "'ESCALATE_GRIEVANCE')",
            name="ck_action_executions_action_type",
        ),
        sa.CheckConstraint(
            "execution_status IN ('SUCCEEDED', 'FAILED', 'DENIED', 'REQUIRES_HUMAN_REVIEW')",
            name="ck_action_executions_status",
        ),
        sa.ForeignKeyConstraint(["grievance_id"], ["operational_grievances.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workflow_run_id"], ["workflow_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index("ix_action_executions_action_type", "action_executions", ["action_type"])
    op.create_index("ix_action_executions_execution_status", "action_executions", ["execution_status"])
    op.create_index("ix_action_executions_grievance_id", "action_executions", ["grievance_id"])
    op.create_index("ix_action_executions_idempotency_key", "action_executions", ["idempotency_key"])
    op.create_index("ix_action_executions_workflow_run_id", "action_executions", ["workflow_run_id"])


def downgrade() -> None:
    op.drop_table("action_executions")
