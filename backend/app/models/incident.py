from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class Incident(Base):
    __tablename__ = "incidents"

    incident_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("grievance_categories.category_id", ondelete="SET NULL"),
        nullable=True,
    )
    department_id: Mapped[str | None] = mapped_column(
        String(20),
        ForeignKey("departments.department_id", ondelete="SET NULL"),
        nullable=True,
    )
    broad_location_taluka: Mapped[str | None] = mapped_column(String(100), nullable=True)
    broad_location_locality: Mapped[str | None] = mapped_column(String(150), nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="OPEN")
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="MEDIUM")
    created_at: Mapped[datetime] = mapped_column(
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

    grievance_links: Mapped[list["IncidentGrievance"]] = relationship(
        back_populates="incident",
        cascade="all, delete-orphan",
    )


class IncidentGrievance(Base):
    __tablename__ = "incident_grievances"
    __table_args__ = (
        UniqueConstraint("incident_id", "grievance_id", name="uq_incident_grievance"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[str] = mapped_column(
        String(30),
        ForeignKey("incidents.incident_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    grievance_id: Mapped[str] = mapped_column(
        String(30),
        ForeignKey("grievances.grievance_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    linked_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    linked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    incident: Mapped["Incident"] = relationship(back_populates="grievance_links")
    grievance: Mapped["Grievance"] = relationship(  # type: ignore[name-defined]
        back_populates="incident_links",
    )
