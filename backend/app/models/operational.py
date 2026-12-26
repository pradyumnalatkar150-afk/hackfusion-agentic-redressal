"""Operational grievance database models (kept separate from historical CSV imports).

Safety guarantees:
- Historical imported grievances (`grievances`) remain untouched and separate.
- No automatic closure mechanism for sensitive cases.
- Incident grouping adds rows to `incident_members` without deleting or merging grievances.
- Notifications are stored strictly as simulated records; no real messages/webhooks are sent.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class GrievanceDraft(Base):
    __tablename__ = "grievance_drafts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128), nullable=True, unique=True, index=True
    )
    complaint_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("grievance_categories.category_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    department_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("departments.department_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    broad_location_taluka: Mapped[str | None] = mapped_column(String(100), nullable=True)
    broad_location_locality: Mapped[str | None] = mapped_column(String(150), nullable=True)
    is_submitted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    submitted_grievance_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("operational_grievances.id", ondelete="SET NULL", use_alter=True, name="fk_draft_submitted_grievance"),
        nullable=True,
        unique=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class OperationalGrievance(Base):
    __tablename__ = "operational_grievances"
    __table_args__ = (
        CheckConstraint(
            "NOT (sensitive AND ai_auto_close_allowed)",
            name="ck_op_grievance_no_sensitive_auto_close",
        ),
        Index("ix_op_grievances_status_created", "status", "created_at"),
        Index("ix_op_grievances_cat_dept", "category_id", "department_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference_number: Mapped[str] = mapped_column(
        String(40), nullable=False, unique=True, index=True
    )
    draft_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("grievance_drafts.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
    )
    complaint_text: Mapped[str] = mapped_column(Text, nullable=False)
    category_id: Mapped[str] = mapped_column(
        String(20),
        ForeignKey("grievance_categories.category_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    department_id: Mapped[str] = mapped_column(
        String(20),
        ForeignKey("departments.department_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    broad_location_taluka: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    broad_location_locality: Mapped[str] = mapped_column(String(150), nullable=False)

    status: Mapped[str] = mapped_column(
        String(40), nullable=False, default="SUBMITTED", index=True
    )
    priority: Mapped[str] = mapped_column(String(20), nullable=False, default="MEDIUM", index=True)
    sla_days: Mapped[int] = mapped_column(Integer, nullable=False)
    sla_due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )

    # Policy flags derived strictly from grievance_categories (never trusted from client input)
    sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    identity_hiding: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    human_review_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ai_auto_close_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    resolution_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    status_history: Mapped[list["GrievanceStatusHistory"]] = relationship(
        back_populates="grievance",
        cascade="all, delete-orphan",
        order_by="GrievanceStatusHistory.created_at",
    )
    assignments: Mapped[list["OperationalGrievanceAssignment"]] = relationship(
        back_populates="grievance",
        cascade="all, delete-orphan",
    )
    incident_memberships: Mapped[list["IncidentMember"]] = relationship(
        back_populates="grievance",
        cascade="all, delete-orphan",
    )
    audit_logs: Mapped[list["OperationalAuditLog"]] = relationship(
        back_populates="grievance",
    )
    human_reviews: Mapped[list["OperationalHumanReview"]] = relationship(
        back_populates="grievance",
        cascade="all, delete-orphan",
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="grievance",
    )
    sla_alerts: Mapped[list["SLAAlert"]] = relationship(
        back_populates="grievance",
        cascade="all, delete-orphan",
    )


class GrievanceStatusHistory(Base):
    __tablename__ = "grievance_status_history"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    grievance_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("operational_grievances.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_status: Mapped[str | None] = mapped_column(String(40), nullable=True)
    to_status: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    changed_by_actor_type: Mapped[str] = mapped_column(String(40), nullable=False)
    changed_by_actor_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )

    grievance: Mapped["OperationalGrievance"] = relationship(back_populates="status_history")


class OperationalGrievanceAssignment(Base):
    __tablename__ = "operational_grievance_assignments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    grievance_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("operational_grievances.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    department_id: Mapped[str] = mapped_column(
        String(20),
        ForeignKey("departments.department_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    assigned_by: Mapped[str] = mapped_column(String(100), nullable=False, default="SYSTEM")
    assigned_to_role: Mapped[str | None] = mapped_column(String(100), nullable=True)
    assignment_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    unassigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    grievance: Mapped["OperationalGrievance"] = relationship(back_populates="assignments")


class OperationalIncident(Base):
    __tablename__ = "operational_incidents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    incident_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("grievance_categories.category_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    department_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("departments.department_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    broad_location_taluka: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    broad_location_locality: Mapped[str | None] = mapped_column(String(150), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="OPEN", index=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="MEDIUM")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    members: Mapped[list["IncidentMember"]] = relationship(
        back_populates="incident",
        cascade="all, delete-orphan",
    )


class IncidentMember(Base):
    """Links individual grievances to an incident without deleting or merging them."""

    __tablename__ = "incident_members"
    __table_args__ = (
        UniqueConstraint("incident_id", "grievance_id", name="uq_incident_member"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("operational_incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    grievance_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("operational_grievances.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    grievance_reference_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    linked_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    linked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    incident: Mapped["OperationalIncident"] = relationship(back_populates="members")
    grievance: Mapped["OperationalGrievance"] = relationship(back_populates="incident_memberships")


class OperationalAuditLog(Base):
    __tablename__ = "operational_audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    grievance_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("operational_grievances.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    actor_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    policy_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    related_entity_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    related_entity_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )

    grievance: Mapped["OperationalGrievance | None"] = relationship(back_populates="audit_logs")


class OperationalHumanReview(Base):
    __tablename__ = "operational_human_reviews"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    grievance_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("operational_grievances.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    review_reason: Mapped[str] = mapped_column(String(200), nullable=False)
    reviewer_role: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reviewer_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    decision: Mapped[str] = mapped_column(String(40), nullable=False, default="PENDING", index=True)
    # Internal-only field; must never be exposed in citizen-facing API responses
    reviewer_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    grievance: Mapped["OperationalGrievance"] = relationship(back_populates="human_reviews")


class Notification(Base):
    """Stores notification states only (simulated/pending/sent/failed). Never sends real messages."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "status IN ('simulated', 'pending', 'sent', 'failed')",
            name="ck_notifications_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    grievance_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("operational_grievances.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    department_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("departments.department_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    channel: Mapped[str] = mapped_column(String(50), nullable=False, default="MOCK_EMAIL")
    recipient_demo: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(255), nullable=True)
    payload_preview: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="simulated", index=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    grievance: Mapped["OperationalGrievance | None"] = relationship(back_populates="notifications")


class SLAAlert(Base):
    __tablename__ = "sla_alerts"
    __table_args__ = (
        CheckConstraint(
            "predicted_breach_risk IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')",
            name="ck_sla_alerts_risk",
        ),
        CheckConstraint(
            "alert_status IN ('OPEN', 'ACKNOWLEDGED', 'RESOLVED')",
            name="ck_sla_alerts_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    grievance_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("operational_grievances.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sla_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    predicted_breach_risk: Mapped[str] = mapped_column(
        String(20), nullable=False, default="LOW", index=True
    )
    alert_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="OPEN", index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    grievance: Mapped["OperationalGrievance"] = relationship(back_populates="sla_alerts")
