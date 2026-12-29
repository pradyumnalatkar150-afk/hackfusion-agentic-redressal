"""Idempotent importer for data/grievance_category_master.csv.

Preserves original CSV IDs, values, and policy flags without sending emails or webhooks.
"""

from __future__ import annotations

import csv
from pathlib import Path

from sqlalchemy.orm import Session

from app.models.reference import GrievanceCategory
from scripts.import_departments import parse_optional_bool, parse_required_bool


def _get_first(row: dict[str, str], *keys: str, default: str = "") -> str:
    for key in keys:
        if key in row and row[key] is not None:
            return row[key].strip()
    return default


def _parse_sla_days(row: dict[str, str], *, context: str) -> int:
    raw_days = _get_first(row, "sla_days", "default_sla_days")
    if raw_days:
        days = int(raw_days)
        if days <= 0:
            raise ValueError(f"{context}: sla_days must be a positive integer, got {days}")
        return days
    raw_hours = _get_first(row, "sla_hours", "default_sla_hours")
    if raw_hours:
        hours = int(raw_hours)
        if hours <= 0:
            raise ValueError(f"{context}: sla_hours must be a positive integer, got {hours}")
        return max(1, (hours + 23) // 24)
    raise ValueError(f"{context}: missing SLA value for category {row.get('category_id')!r}")


def import_categories(session: Session, csv_path: Path) -> dict[str, int]:
    """Upsert grievance categories from CSV into the current transaction without committing."""
    inserted = 0
    updated = 0
    seen_ids: set[str] = set()

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"Empty CSV header in {csv_path}")

        for line_no, row in enumerate(reader, start=2):
            cat_id = _get_first(row, "category_id")
            if not cat_id:
                raise ValueError(f"{csv_path.name}:{line_no}: missing category_id")
            if cat_id in seen_ids:
                raise ValueError(f"{csv_path.name}:{line_no}: duplicate category_id {cat_id!r}")
            seen_ids.add(cat_id)

            context = f"{csv_path.name}:{line_no} ({cat_id})"
            dept_id = _get_first(
                row,
                "responsible_department_id",
                "department_id",
                "default_department_id",
            )
            category_name = _get_first(row, "category", "category_name")
            subcategory = _get_first(row, "subcategory", "sub_category")
            if not dept_id or not category_name or not subcategory:
                raise ValueError(
                    f"{context}: missing required field(s) (category, subcategory, responsible_department_id)"
                )

            sensitive = parse_required_bool(
                _get_first(row, "sensitive", "is_sensitive"),
                field_name="sensitive",
                context=context,
            )
            identity_hiding = parse_required_bool(
                _get_first(row, "identity_hiding", "allow_identity_hiding"),
                field_name="identity_hiding",
                context=context,
            )
            auto_resolution_allowed = parse_required_bool(
                _get_first(
                    row,
                    "auto_resolution_allowed",
                    "ai_auto_close_allowed",
                    "allow_ai_auto_close",
                    "ai_auto_close",
                ),
                field_name="auto_resolution_allowed",
                context=context,
            )
            explicit_human_review = parse_optional_bool(
                _get_first(row, "human_review_required", "requires_human_review")
            )
            human_review_required = (
                explicit_human_review
                if explicit_human_review is not None
                else (sensitive or identity_hiding or not auto_resolution_allowed)
            )

            default_assignee = _get_first(row, "default_assignee") or None

            payload = {
                "category_id": cat_id,
                "category": category_name,
                "subcategory": subcategory,
                "department_id": dept_id,
                "default_assignee": default_assignee,
                "default_priority": (
                    _get_first(row, "default_priority", "priority", default="MEDIUM").upper()
                ),
                "sla_days": _parse_sla_days(row, context=context),
                "sensitive": sensitive,
                "identity_hiding": identity_hiding,
                "ai_auto_close_allowed": auto_resolution_allowed,
                "human_review_required": human_review_required,
                "data_origin": _get_first(row, "data_origin") or None,
                "notes": _get_first(row, "policy_note", "notes") or None,
            }

            existing = session.get(GrievanceCategory, cat_id)
            if existing is None:
                session.add(GrievanceCategory(**payload))
                inserted += 1
            else:
                for key, val in payload.items():
                    setattr(existing, key, val)
                updated += 1

    session.flush()
    return {"inserted": inserted, "updated": updated, "total_in_csv": len(seen_ids)}
