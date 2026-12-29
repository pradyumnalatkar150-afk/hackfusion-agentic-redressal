"""Idempotent importer for data/department_directory.csv.

Never sends mock emails or triggers real webhooks.
"""

from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy.orm import Session

from app.models.reference import Department

REQUIRED_COLUMNS = (
    "department_id",
    "department_name",
    "service_scope",
    "jurisdiction_type",
    "jurisdiction_mapping",
    "contact_email_demo",
    "contact_channel",
    "mock_webhook_id",
)


def parse_bool(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    normalized = value.strip().lower()
    if normalized in {"true", "1", "yes", "y"}:
        return True
    if normalized in {"false", "0", "no", "n", ""}:
        return False
    raise ValueError(f"Invalid boolean value: {value!r}")


def parse_optional_bool(value: str | bool | None) -> bool | None:
    """Parse an optional boolean flag, returning None when omitted or blank."""
    if isinstance(value, bool):
        return value
    if value is None or not value.strip():
        return None
    normalized = value.strip().lower()
    if normalized in {"true", "1", "yes", "y"}:
        return True
    if normalized in {"false", "0", "no", "n"}:
        return False
    raise ValueError(f"Invalid boolean value: {value!r}")


def parse_required_bool(value: str | bool | None, *, field_name: str, context: str) -> bool:
    """Parse a required safety/policy boolean; never silently default missing values to False."""
    parsed = parse_optional_bool(value)
    if parsed is None:
        raise ValueError(
            f"{context}: missing required safety/policy boolean field {field_name!r}; "
            "refusing to silently default to False."
        )
    return parsed


def import_departments(session: Session, csv_path: Path) -> dict[str, int]:
    """Upsert departments from CSV into the current transaction without committing."""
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
            dept_id = (row.get("department_id") or "").strip()
            if not dept_id:
                raise ValueError(f"{csv_path.name}:{line_no}: missing department_id")
            if dept_id in seen_ids:
                raise ValueError(f"{csv_path.name}:{line_no}: duplicate department_id {dept_id!r}")
            seen_ids.add(dept_id)

            payload = {
                "department_id": dept_id,
                "department_name": (row.get("department_name") or "").strip(),
                "service_scope": (row.get("service_scope") or "").strip(),
                "jurisdiction_type": (row.get("jurisdiction_type") or "").strip(),
                "jurisdiction_mapping": (row.get("jurisdiction_mapping") or "").strip(),
                "contact_email_demo": (row.get("contact_email_demo") or "").strip(),
                "contact_channel": (row.get("contact_channel") or "").strip(),
                "mock_webhook_id": (row.get("mock_webhook_id") or "").strip(),
                "is_real_contact": parse_optional_bool(row.get("is_real_contact")),
                "notes": (row.get("notes") or "").strip() or None,
            }

            existing = session.get(Department, dept_id)
            if existing is None:
                session.add(Department(**payload))
                inserted += 1
            else:
                for key, val in payload.items():
                    setattr(existing, key, val)
                updated += 1

    session.flush()
    return {"inserted": inserted, "updated": updated, "total_in_csv": len(seen_ids)}
