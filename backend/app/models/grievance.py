from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class Grievance(Base):
    __tablename__ = "grievances"

    grievance_id: Mapped[str] = mapped_column(String(30), primary_key=True)
    complaint_text: Mapped[str] = mapped_column(Text, nullable=False)

    category_id: Mapped[str] = mapped_column(
        String(20),
        ForeignKey("grievance_categories.category_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    category: Mapped[str] = mapped_column(String(150), nullable=False)
    subcategory: Mapped[str] = mapped_column(String(200), nullable=False)

    department_id: Mapped[str] = mapped_column(
        String(20),
        ForeignKey("departments.department_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    broad_location_taluka: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    broad_location_locality: Mapped[str] = mapped_column(String(150), nullable=False)

    submission_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    resolution_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    status: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    resolution_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    citizen_feedback: Mapped[str | None] = mapped_column(String(100), nullable=True)

    priority: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    sla_days: Mapped[int] = mapped_column(Integer, nullable=False)

    sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    identity_hiding: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    resolution_actor: Mapped[str] = mapped_column(String(50), nullable=False, default="NOT_RESOLVED")
    ai_auto_closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    data_origin: Mapped[str] = mapped_column(String(50), nullable=False, default="SYNTHETIC_DEMO")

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

    category_ref: Mapped["GrievanceCategory"] = relationship(  # type: ignore[name-defined]
        back_populates="grievances",
    )
    department: Mapped["Department"] = relationship(  # type: ignore[name-defined]
        back_populates="grievances",
    )
    incident_links: Mapped[list["IncidentGrievance"]] = relationship(  # type: ignore[name-defined]
        back_populates="grievance",
    )
    assignments: Mapped[list["GrievanceAssignment"]] = relationship(  # type: ignore[name-defined]
        back_populates="grievance",
    )
    sla_records: Mapped[list["SLATracking"]] = relationship(  # type: ignore[name-defined]
        back_populates="grievance",
    )
    notifications: Mapped[list["NotificationLog"]] = relationship(  # type: ignore[name-defined]
        back_populates="grievance",
    )
    reviews: Mapped[list["HumanReview"]] = relationship(  # type: ignore[name-defined]
        back_populates="grievance",
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(  # type: ignore[name-defined]
        back_populates="grievance",
    )
