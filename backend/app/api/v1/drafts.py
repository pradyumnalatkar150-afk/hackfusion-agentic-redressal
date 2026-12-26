"""Draft management and explicit citizen confirmation workflow (Task 3).

Safety guarantees:
- Category master is the single source of truth for department, SLA, and sensitivity flags.
- Confirmation is transactional and idempotent; retries never create duplicate grievances.
- No LLMs, agents, RAG, auto-routing, auto-closure, notifications, or webhooks are invoked.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.operational import (
    GrievanceDraft,
    GrievanceStatusHistory,
    OperationalAuditLog,
    OperationalGrievance,
)
from app.models.reference import Department, GrievanceCategory
from app.schemas.operational import (
    ConfirmDraftResponse,
    DraftCreateRequest,
    DraftResponse,
    DraftUpdateRequest,
)

router = APIRouter(prefix="/drafts", tags=["Drafts"])


def _generate_reference_number(now: datetime) -> str:
    """Generate a unique, human-readable reference number (e.g. HF-2026-A3F91C2B)."""
    return f"HF-{now.year}-{secrets.token_hex(4).upper()}"


def _validate_category_and_department(
    db: Session,
    category_id: str | None,
    department_id: str | None,
) -> tuple[GrievanceCategory | None, Department | None]:
    category = None
    department = None
    if category_id:
        category = db.get(GrievanceCategory, category_id.strip())
        if category is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid category_id: {category_id!r}.",
            )
    if department_id:
        department = db.get(Department, department_id.strip())
        if department is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid department_id: {department_id!r}.",
            )
    return category, department


@router.post("", response_model=DraftResponse, status_code=status.HTTP_201_CREATED)
def create_draft(
    payload: DraftCreateRequest,
    db: Session = Depends(get_db),
) -> GrievanceDraft:
    try:
        if payload.idempotency_key:
            existing = db.scalar(
                select(GrievanceDraft).where(
                    GrievanceDraft.idempotency_key == payload.idempotency_key.strip()
                )
            )
            if existing is not None:
                return existing

        category, department = _validate_category_and_department(
            db, payload.category_id, payload.department_id
        )

        draft = GrievanceDraft(
            idempotency_key=payload.idempotency_key.strip() if payload.idempotency_key else None,
            complaint_text=payload.complaint_text.strip() if payload.complaint_text else None,
            category_id=category.category_id if category else None,
            department_id=department.department_id if department else (category.department_id if category else None),
            broad_location_taluka=payload.broad_location_taluka.strip() if payload.broad_location_taluka else None,
            broad_location_locality=payload.broad_location_locality.strip() if payload.broad_location_locality else None,
            is_submitted=False,
        )
        db.add(draft)
        db.commit()
        db.refresh(draft)
        return draft
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Database error while creating draft.") from exc


@router.get("/{draft_id}", response_model=DraftResponse)
def get_draft(
    draft_id: UUID,
    db: Session = Depends(get_db),
) -> GrievanceDraft:
    try:
        draft = db.get(GrievanceDraft, draft_id)
        if draft is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found.")
        return draft
    except HTTPException:
        raise
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database error while retrieving draft.") from exc


@router.patch("/{draft_id}", response_model=DraftResponse)
def update_draft(
    draft_id: UUID,
    payload: DraftUpdateRequest,
    db: Session = Depends(get_db),
) -> GrievanceDraft:
    try:
        draft = db.get(GrievanceDraft, draft_id)
        if draft is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found.")
        if draft.is_submitted:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Submitted drafts cannot be modified.",
            )

        updates = payload.model_dump(exclude_unset=True)
        if "category_id" in updates or "department_id" in updates:
            category, department = _validate_category_and_department(
                db,
                updates.get("category_id"),
                updates.get("department_id"),
            )
            if "category_id" in updates:
                draft.category_id = category.category_id if category else None
                if category and "department_id" not in updates:
                    draft.department_id = category.department_id
            if "department_id" in updates:
                draft.department_id = department.department_id if department else None

        for field in ("complaint_text", "broad_location_taluka", "broad_location_locality"):
            if field in updates:
                val = updates[field]
                setattr(draft, field, val.strip() if isinstance(val, str) else val)

        db.commit()
        db.refresh(draft)
        return draft
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(status_code=503, detail="Database error while updating draft.") from exc


@router.post("/{draft_id}/confirm", response_model=ConfirmDraftResponse)
def confirm_draft(
    draft_id: UUID,
    db: Session = Depends(get_db),
) -> ConfirmDraftResponse:
    """Explicit citizen confirmation converting an unsubmitted draft into a submitted grievance.

    Runs inside a single database transaction and is idempotent on repeat calls.
    """
    try:
        draft = db.get(GrievanceDraft, draft_id)
        if draft is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found.")

        # Idempotent replay: return existing submitted grievance without creating a duplicate
        if draft.is_submitted and draft.submitted_grievance_id is not None:
            existing = db.get(OperationalGrievance, draft.submitted_grievance_id)
            if existing is not None:
                return ConfirmDraftResponse(
                    grievance_id=existing.id,
                    reference_number=existing.reference_number,
                    status=existing.status,
                    idempotent_replay=True,
                )

        # Also check draft_id uniqueness in case of partial state
        existing_by_draft = db.scalar(
            select(OperationalGrievance).where(OperationalGrievance.draft_id == draft.id)
        )
        if existing_by_draft is not None:
            return ConfirmDraftResponse(
                grievance_id=existing_by_draft.id,
                reference_number=existing_by_draft.reference_number,
                status=existing_by_draft.status,
                idempotent_replay=True,
            )

        # Validate required fields before submission
        missing: list[str] = []
        if not draft.complaint_text or not draft.complaint_text.strip():
            missing.append("complaint_text")
        if not draft.category_id:
            missing.append("category_id")
        if not draft.broad_location_taluka or not draft.broad_location_taluka.strip():
            missing.append("broad_location_taluka")
        if not draft.broad_location_locality or not draft.broad_location_locality.strip():
            missing.append("broad_location_locality")
        if missing:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Missing required field(s) before confirmation: {missing}",
            )

        # Category master is the single source of truth for policy flags & defaults
        category = db.get(GrievanceCategory, draft.category_id)
        if category is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid category_id: {draft.category_id!r}.",
            )

        department_id = draft.department_id or category.department_id
        department = db.get(Department, department_id)
        if department is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid department_id: {department_id!r}.",
            )

        now = datetime.now(timezone.utc)
        reference_number = _generate_reference_number(now)
        sla_due_at = now + timedelta(days=category.sla_days)

        # Never allow AI auto-close on sensitive categories
        ai_auto_close_allowed = bool(category.ai_auto_close_allowed and not category.sensitive)

        grievance = OperationalGrievance(
            reference_number=reference_number,
            draft_id=draft.id,
            complaint_text=draft.complaint_text.strip(),
            category_id=category.category_id,
            department_id=department.department_id,
            broad_location_taluka=draft.broad_location_taluka.strip(),
            broad_location_locality=draft.broad_location_locality.strip(),
            status="SUBMITTED",
            priority=category.default_priority,
            sla_days=category.sla_days,
            sla_due_at=sla_due_at,
            sensitive=category.sensitive,
            identity_hiding=category.identity_hiding,
            human_review_required=bool(category.human_review_required or category.sensitive),
            ai_auto_close_allowed=ai_auto_close_allowed,
            submitted_at=now,
        )
        db.add(grievance)
        db.flush()

        draft.is_submitted = True
        draft.submitted_grievance_id = grievance.id

        db.add(
            GrievanceStatusHistory(
                grievance_id=grievance.id,
                from_status=None,
                to_status="SUBMITTED",
                changed_by_actor_type="CITIZEN",
                changed_by_actor_id=None,
                reason="Explicit citizen confirmation of grievance draft.",
            )
        )
        db.add(
            OperationalAuditLog(
                grievance_id=grievance.id,
                actor_type="CITIZEN",
                actor_id=None,
                action="GRIEVANCE_SUBMITTED",
                confidence=None,
                policy_reason="Policy flags derived strictly from category master.",
                related_entity_type="operational_grievances",
                related_entity_id=str(grievance.id),
                details={
                    "reference_number": reference_number,
                    "draft_id": str(draft.id),
                    "category_id": category.category_id,
                    "department_id": department.department_id,
                    "sensitive": grievance.sensitive,
                },
            )
        )

        db.commit()
        return ConfirmDraftResponse(
            grievance_id=grievance.id,
            reference_number=grievance.reference_number,
            status=grievance.status,
            idempotent_replay=False,
        )
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Confirmation conflict; please retry to retrieve the existing grievance.",
        ) from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise HTTPException(
            status_code=503,
            detail="Database error while confirming draft.",
        ) from exc
