"""Persistent record of controlled, authorized backend action executions."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base

ACTION_TYPES = (
    "ASSIGN_DEPARTMENT",
    "UPDATE_STATUS",
    "CREATE_HUMAN_REVIEW",
    "CREATE_SLA_ALERT",
    "CREATE_NOTIFICATION",
    "ASSOCIATE_INCIDENT",
    "ESCALATE_GRIEVANCE",
)


class ActionExecution(Base):
    __tablename__ = "action_executions"
    __table_args__ = (
        CheckConstraint(
            "action_type IN ("
            "'ASSIGN_DEPARTMENT', 'UPDATE_STATUS', 'CREATE_HUMAN_REVIEW', "
            "'CREATE_SLA_ALERT', 'CREATE_NOTIFICATION', 'ASSOCIATE_INCIDENT', "
            "'ESCALATE_GRIEVANCE')",
            name="ck_action_executions_action_type",
        ),
        CheckConstraint(
            "execution_status IN ('SUCCEEDED', 'FAILED', 'DENIED', 'REQUIRES_HUMAN_REVIEW')",
            name="ck_action_executions_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    idempotency_key: Mapped[str] = mapped_column(
        String(128), nullable=False, unique=True, index=True
    )
    grievance_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("operational_grievances.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workflow_run_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("workflow_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    actor_type: Mapped[str] = mapped_column(String(40), nullable=False, default="SYSTEM")
    actor_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    policy_decision: Mapped[str] = mapped_column(String(30), nullable=False)
    authorization_result: Mapped[str] = mapped_column(String(30), nullable=False)
    execution_status: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    result_details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
