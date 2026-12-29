"""Dataset validation and transactional CSV-to-PostgreSQL import orchestrator.

Import order:
  1. Departments (department_directory.csv)
  2. Grievance Categories (grievance_category_master.csv)
  3. Historical Grievances (mock_grievance_history.csv)
  4. Validate counts, foreign keys, duplicates, missing values, and category policy flags
  5. Commit on success, rollback on any error or failed validation check

Never sends mock emails or triggers real webhooks.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

# Allow running directly as `python scripts/validate_datasets.py`
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.models.grievance import Grievance  # noqa: E402
from app.models.reference import Department, GrievanceCategory  # noqa: E402
from scripts.import_categories import import_categories  # noqa: E402
from scripts.import_departments import import_departments  # noqa: E402
from scripts.import_history import import_history  # noqa: E402

EXPECTED_DEPARTMENTS = 20
EXPECTED_CATEGORIES = 30
EXPECTED_GRIEVANCES = 800

DEFAULT_DATA_DIR = BACKEND_DIR.parent / "data"


def validate_loaded_data(
    session: Session,
    *,
    expected_departments: int = EXPECTED_DEPARTMENTS,
    expected_categories: int = EXPECTED_CATEGORIES,
    expected_grievances: int = EXPECTED_GRIEVANCES,
) -> dict[str, Any]:
    """Validate counts, foreign keys, missing values, and policy flags in the active session."""
    errors: list[str] = []
    warnings: list[str] = []

    dept_count = session.scalar(select(func.count()).select_from(Department)) or 0
    cat_count = session.scalar(select(func.count()).select_from(GrievanceCategory)) or 0
    griev_count = session.scalar(select(func.count()).select_from(Grievance)) or 0

    if dept_count != expected_departments:
        errors.append(
            f"Expected {expected_departments} departments, found {dept_count}."
        )
    if cat_count != expected_categories:
        errors.append(
            f"Expected {expected_categories} categories, found {cat_count}."
        )
    if griev_count != expected_grievances:
        errors.append(
            f"Expected {expected_grievances} historical grievances, found {griev_count}."
        )

    # Index master tables for fast relationship & policy checks
    dept_ids = set(session.scalars(select(Department.department_id)).all())
    categories = {
        c.category_id: c for c in session.scalars(select(GrievanceCategory)).all()
    }

    # Check category -> department FKs and safety rules
    orphan_categories = [
        c.category_id for c in categories.values() if c.department_id not in dept_ids
    ]
    if orphan_categories:
        errors.append(
            f"Categories referencing unknown department_id: {orphan_categories[:10]}"
        )

    unsafe_auto_close_categories = [
        c.category_id
        for c in categories.values()
        if (c.sensitive or c.identity_hiding) and c.ai_auto_close_allowed
    ]
    if unsafe_auto_close_categories:
        errors.append(
            f"Sensitive/identity-hiding categories cannot allow auto-resolution: "
            f"{unsafe_auto_close_categories[:10]}"
        )

    missing_assignees = [
        c.category_id
        for c in categories.values()
        if not c.default_assignee or not c.default_assignee.strip()
    ]
    if missing_assignees:
        warnings.append(
            f"{len(missing_assignees)} category record(s) missing default_assignee "
            f"(first 5: {missing_assignees[:5]})"
        )

    # Check mock-contact safety flag on departments
    real_contacts = session.scalars(
        select(Department.department_id).where(Department.is_real_contact.is_(True))
    ).all()
    if real_contacts:
        warnings.append(
            f"Departments marked is_real_contact=True: {real_contacts}"
        )

    # Check grievances for FK integrity, missing values, and policy flags
    missing_complaint_text = 0
    orphan_grievance_cats: list[str] = []
    orphan_grievance_depts: list[str] = []
    dept_mismatch_with_category: list[str] = []
    sensitive_auto_closed: list[str] = []
    policy_flag_mismatches: list[str] = []

    for g in session.scalars(select(Grievance)).all():
        if not g.complaint_text or not g.complaint_text.strip():
            missing_complaint_text += 1
        cat = categories.get(g.category_id)
        if cat is None:
            orphan_grievance_cats.append(g.grievance_id)
        else:
            if g.department_id != cat.department_id:
                dept_mismatch_with_category.append(
                    f"{g.grievance_id} ({g.department_id} != {cat.department_id})"
                )
            if g.sensitive != cat.sensitive:
                policy_flag_mismatches.append(
                    f"{g.grievance_id}: sensitive={g.sensitive} vs category={cat.sensitive}"
                )
            if g.identity_hiding != cat.identity_hiding:
                policy_flag_mismatches.append(
                    f"{g.grievance_id}: identity_hiding={g.identity_hiding} vs category={cat.identity_hiding}"
                )
        if g.department_id not in dept_ids:
            orphan_grievance_depts.append(g.grievance_id)
        if g.sensitive and g.ai_auto_closed:
            sensitive_auto_closed.append(g.grievance_id)

    if missing_complaint_text:
        errors.append(f"{missing_complaint_text} grievance(s) have empty complaint_text.")
    if orphan_grievance_cats:
        errors.append(
            f"Grievances referencing unknown category_id: {orphan_grievance_cats[:10]}"
        )
    if orphan_grievance_depts:
        errors.append(
            f"Grievances referencing unknown department_id: {orphan_grievance_depts[:10]}"
        )
    if dept_mismatch_with_category:
        errors.append(
            f"Grievances whose department_id differs from category master: {dept_mismatch_with_category[:10]}"
        )
    if sensitive_auto_closed:
        errors.append(
            f"Sensitive grievances must never be AI auto-closed: {sensitive_auto_closed[:10]}"
        )
    if policy_flag_mismatches:
        warnings.append(
            f"{len(policy_flag_mismatches)} grievance policy flag difference(s) vs category master "
            f"(first 5: {policy_flag_mismatches[:5]})"
        )

    return {
        "valid": len(errors) == 0,
        "counts": {
            "departments": dept_count,
            "categories": cat_count,
            "grievances": griev_count,
        },
        "expected_counts": {
            "departments": expected_departments,
            "categories": expected_categories,
            "grievances": expected_grievances,
        },
        "errors": errors,
        "warnings": warnings,
    }


def run_import_pipeline(
    session: Session,
    data_dir: Path = DEFAULT_DATA_DIR,
    *,
    expected_departments: int = EXPECTED_DEPARTMENTS,
    expected_categories: int = EXPECTED_CATEGORIES,
    expected_grievances: int = EXPECTED_GRIEVANCES,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Execute the full dependency-ordered import inside a single transaction.

    Commits only if every step and validation check passes and dry_run is False;
    otherwise rolls back safely.
    """
    dept_csv = data_dir / "department_directory.csv"
    cat_csv = data_dir / "grievance_category_master.csv"
    hist_csv = data_dir / "mock_grievance_history.csv"

    report: dict[str, Any] = {
        "status": "failed",
        "dry_run": dry_run,
        "data_dir": str(data_dir),
        "steps": {},
        "validation": {},
    }

    try:
        report["steps"]["departments"] = import_departments(session, dept_csv)
        report["steps"]["categories"] = import_categories(session, cat_csv)
        report["steps"]["grievances"] = import_history(session, hist_csv)

        validation = validate_loaded_data(
            session,
            expected_departments=expected_departments,
            expected_categories=expected_categories,
            expected_grievances=expected_grievances,
        )
        report["validation"] = validation

        if not validation["valid"]:
            session.rollback()
            report["status"] = "rolled_back"
            return report

        if dry_run:
            session.rollback()
            report["status"] = "dry_run_success"
            return report

        session.commit()
        report["status"] = "success"
        return report
    except Exception as exc:
        session.rollback()
        report["status"] = "rolled_back"
        report["error"] = str(exc)
        return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Import and validate HackFusion CSV datasets.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Path to the data/ directory containing the three CSV files.",
    )
    parser.add_argument(
        "--report-json",
        type=Path,
        default=None,
        help="Optional path to write the JSON import & validation report.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate the full import inside a transaction, then roll back without committing.",
    )
    args = parser.parse_args()

    from app.database.connection import SessionLocal

    with SessionLocal() as session:
        report = run_import_pipeline(
            session,
            data_dir=args.data_dir,
            dry_run=args.dry_run,
        )

    formatted = json.dumps(report, indent=2)
    print(formatted)

    if args.report_json is not None:
        args.report_json.write_text(formatted + "\n", encoding="utf-8")

    return 0 if report["status"] in {"success", "dry_run_success"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
