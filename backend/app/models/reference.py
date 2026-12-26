from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class Department(Base):
    __tablename__ = "departments"

    department_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    department_name: Mapped[str] = mapped_column(String(200), nullable=False)
    service_scope: Mapped[str] = mapped_column(Text, nullable=False)
    jurisdiction_type: Mapped[str] = mapped_column(String(100), nullable=False)
    jurisdiction_mapping: Mapped[str] = mapped_column(Text, nullable=False)
    contact_email_demo: Mapped[str] = mapped_column(String(255), nullable=False)
    contact_channel: Mapped[str] = mapped_column(String(100), nullable=False)
    mock_webhook_id: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    is_real_contact: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    categories: Mapped[list["GrievanceCategory"]] = relationship(
        back_populates="department",
    )
    grievances: Mapped[list["Grievance"]] = relationship(  # type: ignore[name-defined]
        back_populates="department",
    )


class GrievanceCategory(Base):
    __tablename__ = "grievance_categories"

    category_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    category: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    subcategory: Mapped[str] = mapped_column(String(200), nullable=False)
    department_id: Mapped[str] = mapped_column(
        String(20),
        ForeignKey("departments.department_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    default_priority: Mapped[str] = mapped_column(String(20), nullable=False, default="MEDIUM")
    sla_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    identity_hiding: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    ai_auto_close_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    human_review_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    data_origin: Mapped[str | None] = mapped_column(String(50), nullable=True, default="SYNTHETIC_DEMO")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    department: Mapped["Department"] = relationship(back_populates="categories")
    grievances: Mapped[list["Grievance"]] = relationship(  # type: ignore[name-defined]
        back_populates="category_ref",
    )
