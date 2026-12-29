"""Idempotent importer for data/mock_grievance_history.csv.

Preserves all 20 original CSV columns, IDs, and values without sending emails or webhooks.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from app.models.grievance import Grievance
from scripts.import_departments import parse_required_bool

REQUIRED_COLUMNS = (
    "grievance_id",
    "complaint_text",
    "category_id",
    "category",
    "subcategory",
    "department_id",
    "broad_location_taluka",
    "broad_location_locality",
    "submission_date",
    "status",
    "priority",
    "sla_days",
    "sensitive",
    "identity_hiding",
    "resolution_actor",
    "ai_auto_closed",
)


def _parse_optional_date(raw: str | None) -> date | None:
    if not raw or not raw.strip():
        return None
    return date.fromisoformat(raw.strip())


def import_history(session: Session, csv_path: Path) -> dict[str, int]:
    """Upsert historical grievances from CSV into the current transaction without committing."""
    inserted = 0
    updated = 0
    seen_ids: set[str] = set()

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"Empty CSV header in {csv_path}")
        missing_cols = [c for c in REQUIRED_COLUMNS if c not in reader.fieldnames]
        if missing_cols:
            raise ValueError(f"Missing required columns in {csv_path.name}: {missing_cols}")

        for line_no, row in enumerate(reader, start=2):
            grievance_id = (row.get("grievance_id") or "").strip()
            if not grievance_id:
                raise ValueError(f"{csv_path.name}:{line_no}: missing grievance_id")
            if grievance_id in seen_ids:
                raise ValueError(
                    f"{csv_path.name}:{line_no}: duplicate grievance_id {grievance_id!r}"
                )
            seen_ids.add(grievance_id)

            submission_date = _parse_optional_date(row.get("submission_date"))
            if submission_date is None:
                raise ValueError(
                    f"{csv_path.name}:{line_no}: missing submission_date for {grievance_id!r}"
                )

            context = f"{csv_path.name}:{line_no} ({grievance_id})"
            sla_raw = (row.get("sla_days") or "").strip()
            sla_days = int(sla_raw)
            if sla_days <= 0:
                raise ValueError(f"{context}: sla_days must be a positive integer, got {sla_days}")

            payload = {
                "grievance_id": grievance_id,
                "complaint_text": (row.get("complaint_text") or "").strip(),
                "category_id": (row.get("category_id") or "").strip(),
                "category": (row.get("category") or "").strip(),
                "subcategory": (row.get("subcategory") or "").strip(),
                "department_id": (row.get("department_id") or "").strip(),
                "broad_location_taluka": (row.get("broad_location_taluka") or "").strip(),
                "broad_location_locality": (row.get("broad_location_locality") or "").strip(),
                "submission_date": submission_date,
                "resolution_date": _parse_optional_date(row.get("resolution_date")),
                "status": (row.get("status") or "").strip(),
                "resolution_text": (row.get("resolution_text") or "").strip() or None,
                "citizen_feedback": (row.get("citizen_feedback") or "").strip() or None,
                "priority": (row.get("priority") or "").strip(),
                "sla_days": sla_days,
                "sensitive": parse_required_bool(
                    row.get("sensitive"), field_name="sensitive", context=context
                ),
                "identity_hiding": parse_required_bool(
                    row.get("identity_hiding"), field_name="identity_hiding", context=context
                ),
                "resolution_actor": (row.get("resolution_actor") or "").strip() or "NOT_RESOLVED",
                "ai_auto_closed": parse_required_bool(
                    row.get("ai_auto_closed"), field_name="ai_auto_closed", context=context
                ),
                "data_origin": (row.get("data_origin") or "").strip() or None,
            }

            existing = session.get(Grievance, grievance_id)
            if existing is None:
                session.add(Grievance(**payload))
                inserted += 1
            else:
                for key, val in payload.items():
                    setattr(existing, key, val)
                updated += 1

    session.flush()
    return {"inserted": inserted, "updated": updated, "total_in_csv": len(seen_ids)}
