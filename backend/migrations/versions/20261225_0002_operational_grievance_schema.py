"""Add operational grievance database schema (Task 2).

Revision ID: 20261225_0002
Revises:
Create Date: 2026-12-25 22:12:00.000000

NOTE:
If you already generated an initial migration in migrations/versions/,
update `down_revision` below to that revision ID before running `alembic upgrade head`.
This migration leaves all existing historical CSV tables untouched.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261225_0002"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. grievance_drafts
    op.create_table(
        "grievance_drafts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("complaint_text", sa.Text(), nullable=True),
        sa.Column("category_id", sa.String(length=20), nullable=True),
        sa.Column("department_id", sa.String(length=20), nullable=True),
        sa.Column("broad_location_taluka", sa.String(length=100), nullable=True),
        sa.Column("broad_location_locality", sa.String(length=150), nullable=True),
        sa.Column("is_submitted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("submitted_grievance_id", sa.Uuid(), nullable=True),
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
        sa.ForeignKeyConstraint(["category_id"], ["grievance_categories.category_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.department_id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
        sa.UniqueConstraint("submitted_grievance_id"),
    )
    op.create_index("ix_grievance_drafts_category_id", "grievance_drafts", ["category_id"])
    op.create_index("ix_grievance_drafts_department_id", "grievance_drafts", ["department_id"])
    op.create_index("ix_grievance_drafts_idempotency_key", "grievance_drafts", ["idempotency_key"])
    op.create_index("ix_grievance_drafts_is_submitted", "grievance_drafts", ["is_submitted"])

    # 2. operational_grievances
    op.create_table(
        "operational_grievances",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("reference_number", sa.String(length=40), nullable=False),
        sa.Column("draft_id", sa.Uuid(), nullable=True),
        sa.Column("complaint_text", sa.Text(), nullable=False),
        sa.Column("category_id", sa.String(length=20), nullable=False),
        sa.Column("department_id", sa.String(length=20), nullable=False),
        sa.Column("broad_location_taluka", sa.String(length=100), nullable=False),
        sa.Column("broad_location_locality", sa.String(length=150), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="SUBMITTED"),
        sa.Column("priority", sa.String(length=20), nullable=False, server_default="MEDIUM"),
        sa.Column("sla_days", sa.Integer(), nullable=False),
        sa.Column("sla_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sensitive", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("identity_hiding", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("human_review_required", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("ai_auto_close_allowed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("resolution_text", sa.Text(), nullable=True),
        sa.Column(
            "submitted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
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
            "NOT (sensitive AND ai_auto_close_allowed)",
            name="ck_op_grievance_no_sensitive_auto_close",
        ),
        sa.ForeignKeyConstraint(["category_id"], ["grievance_categories.category_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.department_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["draft_id"], ["grievance_drafts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("draft_id"),
        sa.UniqueConstraint("reference_number"),
    )
    op.create_index("ix_operational_grievances_broad_location_taluka", "operational_grievances", ["broad_location_taluka"])
    op.create_index("ix_operational_grievances_category_id", "operational_grievances", ["category_id"])
    op.create_index("ix_operational_grievances_department_id", "operational_grievances", ["department_id"])
    op.create_index("ix_operational_grievances_priority", "operational_grievances", ["priority"])
    op.create_index("ix_operational_grievances_reference_number", "operational_grievances", ["reference_number"])
    op.create_index("ix_operational_grievances_sensitive", "operational_grievances", ["sensitive"])
    op.create_index("ix_operational_grievances_sla_due_at", "operational_grievances", ["sla_due_at"])
    op.create_index("ix_operational_grievances_status", "operational_grievances", ["status"])
    op.create_index("ix_operational_grievances_submitted_at", "operational_grievances", ["submitted_at"])
    op.create_index("ix_op_grievances_status_created", "operational_grievances", ["status", "created_at"])
    op.create_index("ix_op_grievances_cat_dept", "operational_grievances", ["category_id", "department_id"])

    # Deferred FK from grievance_drafts.submitted_grievance_id -> operational_grievances.id
    op.create_foreign_key(
        "fk_draft_submitted_grievance",
        "grievance_drafts",
        "operational_grievances",
        ["submitted_grievance_id"],
        ["id"],
        ondelete="SET NULL",
    )

    # 3. grievance_status_history
    op.create_table(
        "grievance_status_history",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("grievance_id", sa.Uuid(), nullable=False),
        sa.Column("from_status", sa.String(length=40), nullable=True),
        sa.Column("to_status", sa.String(length=40), nullable=False),
        sa.Column("changed_by_actor_type", sa.String(length=40), nullable=False),
        sa.Column("changed_by_actor_id", sa.String(length=100), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["grievance_id"], ["operational_grievances.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_grievance_status_history_created_at", "grievance_status_history", ["created_at"])
    op.create_index("ix_grievance_status_history_grievance_id", "grievance_status_history", ["grievance_id"])
    op.create_index("ix_grievance_status_history_to_status", "grievance_status_history", ["to_status"])

    # 4. operational_grievance_assignments
    op.create_table(
        "operational_grievance_assignments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("grievance_id", sa.Uuid(), nullable=False),
        sa.Column("department_id", sa.String(length=20), nullable=False),
        sa.Column("assigned_by", sa.String(length=100), nullable=False, server_default="SYSTEM"),
        sa.Column("assigned_to_role", sa.String(length=100), nullable=True),
        sa.Column("assignment_reason", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("unassigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["department_id"], ["departments.department_id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["grievance_id"], ["operational_grievances.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_op_grievance_assignments_dept_id", "operational_grievance_assignments", ["department_id"])
    op.create_index("ix_op_grievance_assignments_grievance_id", "operational_grievance_assignments", ["grievance_id"])
    op.create_index("ix_op_grievance_assignments_is_active", "operational_grievance_assignments", ["is_active"])

    # 5. operational_incidents
    op.create_table(
        "operational_incidents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("incident_code", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("category_id", sa.String(length=20), nullable=True),
        sa.Column("department_id", sa.String(length=20), nullable=True),
        sa.Column("broad_location_taluka", sa.String(length=100), nullable=True),
        sa.Column("broad_location_locality", sa.String(length=150), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="OPEN"),
        sa.Column("severity", sa.String(length=20), nullable=False, server_default="MEDIUM"),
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
        sa.ForeignKeyConstraint(["category_id"], ["grievance_categories.category_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["department_id"], ["departments.department_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("incident_code"),
    )
    op.create_index("ix_operational_incidents_broad_location_taluka", "operational_incidents", ["broad_location_taluka"])
    op.create_index("ix_operational_incidents_category_id", "operational_incidents", ["category_id"])
    op.create_index("ix_operational_incidents_department_id", "operational_incidents", ["department_id"])
    op.create_index("ix_operational_incidents_incident_code", "operational_incidents", ["incident_code"])
    op.create_index("ix_operational_incidents_status", "operational_incidents", ["status"])

    # 6. incident_members
    op.create_table(
        "incident_members",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("grievance_id", sa.Uuid(), nullable=False),
        sa.Column("grievance_reference_number", sa.String(length=40), nullable=False),
        sa.Column("linked_reason", sa.String(length=255), nullable=True),
        sa.Column(
            "linked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["grievance_id"], ["operational_grievances.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["incident_id"], ["operational_incidents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("incident_id", "grievance_id", name="uq_incident_member"),
    )
    op.create_index("ix_incident_members_grievance_id", "incident_members", ["grievance_id"])
    op.create_index("ix_incident_members_grievance_reference_number", "incident_members", ["grievance_reference_number"])
    op.create_index("ix_incident_members_incident_id", "incident_members", ["incident_id"])

    # 7. operational_audit_logs
    op.create_table(
        "operational_audit_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("grievance_id", sa.Uuid(), nullable=True),
        sa.Column("actor_type", sa.String(length=40), nullable=False),
        sa.Column("actor_id", sa.String(length=100), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("policy_reason", sa.Text(), nullable=True),
        sa.Column("related_entity_type", sa.String(length=60), nullable=True),
        sa.Column("related_entity_id", sa.String(length=100), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["grievance_id"], ["operational_grievances.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_operational_audit_logs_action", "operational_audit_logs", ["action"])
    op.create_index("ix_operational_audit_logs_actor_type", "operational_audit_logs", ["actor_type"])
    op.create_index("ix_operational_audit_logs_created_at", "operational_audit_logs", ["created_at"])
    op.create_index("ix_operational_audit_logs_grievance_id", "operational_audit_logs", ["grievance_id"])

    # 8. operational_human_reviews
    op.create_table(
        "operational_human_reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("grievance_id", sa.Uuid(), nullable=False),
        sa.Column("review_reason", sa.String(length=200), nullable=False),
        sa.Column("reviewer_role", sa.String(length=100), nullable=True),
        sa.Column("reviewer_id", sa.String(length=100), nullable=True),
        sa.Column("decision", sa.String(length=40), nullable=False, server_default="PENDING"),
        sa.Column("reviewer_notes", sa.Text(), nullable=True),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["grievance_id"], ["operational_grievances.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_operational_human_reviews_decision", "operational_human_reviews", ["decision"])
    op.create_index("ix_operational_human_reviews_grievance_id", "operational_human_reviews", ["grievance_id"])

    # 9. notifications
    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("grievance_id", sa.Uuid(), nullable=True),
        sa.Column("department_id", sa.String(length=20), nullable=True),
        sa.Column("channel", sa.String(length=50), nullable=False, server_default="MOCK_EMAIL"),
        sa.Column("recipient_demo", sa.String(length=255), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=True),
        sa.Column("payload_preview", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="simulated"),
        sa.Column("is_simulated", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('simulated', 'pending', 'sent', 'failed')",
            name="ck_notifications_status",
        ),
        sa.ForeignKeyConstraint(["department_id"], ["departments.department_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["grievance_id"], ["operational_grievances.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notifications_department_id", "notifications", ["department_id"])
    op.create_index("ix_notifications_grievance_id", "notifications", ["grievance_id"])
    op.create_index("ix_notifications_status", "notifications", ["status"])

    # 10. sla_alerts
    op.create_table(
        "sla_alerts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("grievance_id", sa.Uuid(), nullable=False),
        sa.Column("sla_deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("predicted_breach_risk", sa.String(length=20), nullable=False, server_default="LOW"),
        sa.Column("alert_status", sa.String(length=20), nullable=False, server_default="OPEN"),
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
            "predicted_breach_risk IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name="ck_sla_alerts_risk",
        ),
        sa.CheckConstraint(
            "alert_status IN ('OPEN', 'ACKNOWLEDGED', 'RESOLVED')",
            name="ck_sla_alerts_status",
        ),
        sa.ForeignKeyConstraint(["grievance_id"], ["operational_grievances.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_sla_alerts_alert_status", "sla_alerts", ["alert_status"])
    op.create_index("ix_sla_alerts_grievance_id", "sla_alerts", ["grievance_id"])
    op.create_index("ix_sla_alerts_predicted_breach_risk", "sla_alerts", ["predicted_breach_risk"])
    op.create_index("ix_sla_alerts_sla_deadline", "sla_alerts", ["sla_deadline"])


def downgrade() -> None:
    op.drop_table("sla_alerts")
    op.drop_table("notifications")
    op.drop_table("operational_human_reviews")
    op.drop_table("operational_audit_logs")
    op.drop_table("incident_members")
    op.drop_table("operational_incidents")
    op.drop_table("operational_grievance_assignments")
    op.drop_table("grievance_status_history")
    op.drop_constraint("fk_draft_submitted_grievance", "grievance_drafts", type_="foreignkey")
    op.drop_table("operational_grievances")
    op.drop_table("grievance_drafts")
