"""Predictive SLA Intelligence and Proactive Alert Service.

Uses an interpretable, transparent rule-based baseline (`sla-rules-v1.0`).
- Never calls an LLM for SLA arithmetic or risk scoring.
- Never fabricates calibrated probability estimates.
- Never automatically closes, rejects, or alters a grievance based on risk score.
- Prevents duplicate active alerts for the same grievance and risk condition.
- Records alert creation and acknowledgements in `operational_audit_logs`.
- Never sends real emails, WhatsApp messages, or webhooks.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.grievance import Grievance
from app.models.operational import (
    OperationalAuditLog,
    OperationalGrievance,
    SLAAlert,
)
from app.schemas.sla import (
    DepartmentPerformanceItem,
    SLAAssessmentResponse,
    SLAOverviewResponse,
)

MODEL_VERSION = "sla-rules-v1.0"
MIN_HISTORICAL_SAMPLE = 5
APPROACHING_FRACTION_REMAINING = 0.25  # <= 25% SLA remaining
CLOSED_STATUSES = {"RESOLVED", "CLOSED"}


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _historical_breach_stats(
    db: Session,
    *,
    department_id: str,
    category_id: str,
) -> tuple[int, float | None]:
    """Compute historical breach rate ONLY when sample size >= MIN_HISTORICAL_SAMPLE."""
    rows = db.execute(
        select(
            Grievance.submission_date,
            Grievance.resolution_date,
            Grievance.sla_days,
        ).where(
            Grievance.department_id == department_id,
            Grievance.category_id == category_id,
            Grievance.resolution_date.is_not(None),
        )
    ).all()

    total = len(rows)
    if total < MIN_HISTORICAL_SAMPLE:
        return total, None

    breaches = 0
    for sub_date, res_date, sla_days in rows:
        if sla_days and sla_days > 0 and (res_date - sub_date).days > sla_days:
            breaches += 1
    return total, breaches / total


def assess_grievance_sla(
    db: Session,
    grievance: OperationalGrievance,
    *,
    now: datetime | None = None,
) -> SLAAssessmentResponse:
    """Assess SLA state and compute a transparent rule-based breach risk score."""
    current_time = _ensure_utc(now or datetime.now(timezone.utc))
    submitted_at = _ensure_utc(grievance.submitted_at)
    status_upper = (grievance.status or "").strip().upper()

    age_hours = max(0.0, (current_time - submitted_at).total_seconds() / 3600.0)
    sample_size, hist_breach_rate = _historical_breach_stats(
        db,
        department_id=grievance.department_id,
        category_id=grievance.category_id,
    )

    # Resolved / closed grievances have zero active breach risk
    if status_upper in CLOSED_STATUSES:
        deadline = (
            _ensure_utc(grievance.sla_due_at)
            if grievance.sla_due_at
            else (submitted_at + timedelta(days=grievance.sla_days) if grievance.sla_days and grievance.sla_days > 0 else None)
        )
        return SLAAssessmentResponse(
            grievance_id=grievance.id,
            reference_number=grievance.reference_number,
            sla_days=grievance.sla_days,
            sla_deadline=deadline,
            sla_state=status_upper,
            hours_remaining=0.0,
            age_hours=round(age_hours, 2),
            risk_score=0.0,
            risk_level="LOW",
            predicted_breach=False,
            contributing_factors=[f"Grievance is already {status_upper}."],
            recommended_intervention="No SLA intervention required.",
            model_version=MODEL_VERSION,
            historical_sample_size=sample_size,
            historical_breach_rate=round(hist_breach_rate, 4) if hist_breach_rate is not None else None,
        )

    # Missing or invalid SLA metadata fails safe
    if grievance.sla_days is None or grievance.sla_days <= 0:
        return SLAAssessmentResponse(
            grievance_id=grievance.id,
            reference_number=grievance.reference_number,
            sla_days=grievance.sla_days,
            sla_deadline=None,
            sla_state="UNKNOWN_SLA",
            hours_remaining=None,
            age_hours=round(age_hours, 2),
            risk_score=0.50,
            risk_level="MEDIUM",
            predicted_breach=False,
            contributing_factors=["Missing or invalid SLA metadata (sla_days <= 0)."],
            recommended_intervention="Verify SLA policy with category master and assign officer review.",
            model_version=MODEL_VERSION,
            historical_sample_size=sample_size,
            historical_breach_rate=round(hist_breach_rate, 4) if hist_breach_rate is not None else None,
        )

    deadline = (
        _ensure_utc(grievance.sla_due_at)
        if grievance.sla_due_at
        else submitted_at + timedelta(days=grievance.sla_days)
    )
    total_hours = float(grievance.sla_days) * 24.0
    hours_remaining = (deadline - current_time).total_seconds() / 3600.0
    elapsed_fraction = max(0.0, min(1.0, age_hours / total_hours))

    factors: list[str] = []
    # Factor 1: Time consumption (0.0 - 0.60)
    time_component = elapsed_fraction * 0.60
    if hours_remaining < 0:
        sla_state = "BREACHED"
        time_component = 0.60
        factors.append(f"SLA breached by {abs(hours_remaining):.1f} hours.")
    elif hours_remaining <= total_hours * APPROACHING_FRACTION_REMAINING:
        sla_state = "APPROACHING_DEADLINE"
        factors.append(f"Approaching SLA deadline ({hours_remaining:.1f} hours remaining).")
    else:
        sla_state = "ACTIVE"
        factors.append(f"Elapsed {elapsed_fraction * 100:.0f}% of SLA window ({hours_remaining:.1f}h remaining).")

    # Factor 2: Priority weight (0.0 - 0.15)
    priority_weights = {"CRITICAL": 0.15, "HIGH": 0.10, "MEDIUM": 0.05, "LOW": 0.0}
    priority_key = (grievance.priority or "MEDIUM").strip().upper()
    priority_component = priority_weights.get(priority_key, 0.05)
    if priority_component > 0:
        factors.append(f"Priority {priority_key} adds {priority_component:.2f} risk weight.")

    # Factor 3: Historical department/category breach rate (0.0 - 0.25)
    hist_component = 0.0
    if hist_breach_rate is not None:
        hist_component = hist_breach_rate * 0.25
        factors.append(
            f"Historical breach rate {hist_breach_rate * 100:.0f}% (n={sample_size}) adds {hist_component:.2f}."
        )
    else:
        factors.append(
            f"Insufficient historical data (n={sample_size} < {MIN_HISTORICAL_SAMPLE}); historical factor skipped."
        )

    risk_score = round(min(1.0, time_component + priority_component + hist_component), 4)

    if sla_state == "BREACHED":
        risk_level = "CRITICAL" if priority_key == "CRITICAL" else "HIGH"
        predicted_breach = True
        intervention = "Escalate immediately to department head and document breach reason."
    elif risk_score >= 0.70:
        risk_level = "HIGH"
        predicted_breach = True
        intervention = "Proactively escalate to department supervisor before deadline."
    elif risk_score >= 0.40:
        risk_level = "MEDIUM"
        predicted_breach = False
        intervention = "Send internal queue reminder and monitor progress closely."
    else:
        risk_level = "LOW"
        predicted_breach = False
        intervention = "Standard SLA monitoring."

    return SLAAssessmentResponse(
        grievance_id=grievance.id,
        reference_number=grievance.reference_number,
        sla_days=grievance.sla_days,
        sla_deadline=deadline,
        sla_state=sla_state,
        hours_remaining=round(hours_remaining, 2),
        age_hours=round(age_hours, 2),
        risk_score=risk_score,
        risk_level=risk_level,
        predicted_breach=predicted_breach,
        contributing_factors=factors,
        recommended_intervention=intervention,
        model_version=MODEL_VERSION,
        historical_sample_size=sample_size,
        historical_breach_rate=round(hist_breach_rate, 4) if hist_breach_rate is not None else None,
    )


def create_alert_if_needed(
    db: Session,
    assessment: SLAAssessmentResponse,
) -> SLAAlert | None:
    """Create a proactive SLAAlert for MEDIUM/HIGH/CRITICAL risk without duplicating active alerts."""
    if assessment.risk_level not in {"MEDIUM", "HIGH", "CRITICAL"}:
        return None
    if assessment.sla_deadline is None:
        return None

    existing = db.scalar(
        select(SLAAlert).where(
            SLAAlert.grievance_id == assessment.grievance_id,
            SLAAlert.predicted_breach_risk == assessment.risk_level,
            SLAAlert.alert_status.in_(("OPEN", "ACKNOWLEDGED")),
        )
    )
    if existing is not None:
        return None

    alert = SLAAlert(
        grievance_id=assessment.grievance_id,
        sla_deadline=assessment.sla_deadline,
        predicted_breach_risk=assessment.risk_level,
        alert_status="OPEN",
    )
    db.add(alert)
    db.flush()

    db.add(
        OperationalAuditLog(
            grievance_id=assessment.grievance_id,
            actor_type="SLA_ENGINE",
            actor_id=MODEL_VERSION,
            action="SLA_ALERT_CREATED",
            confidence=assessment.risk_score,
            policy_reason="; ".join(assessment.contributing_factors),
            related_entity_type="sla_alerts",
            related_entity_id=str(alert.id),
            details={
                "risk_level": assessment.risk_level,
                "sla_state": assessment.sla_state,
                "predicted_breach": assessment.predicted_breach,
                "model_version": MODEL_VERSION,
            },
        )
    )
    return alert


def evaluate_all_active_slas(
    db: Session,
    *,
    now: datetime | None = None,
) -> dict[str, int]:
    """Idempotent batch job to evaluate all operational grievances and emit proactive alerts."""
    grievances = list(db.scalars(select(OperationalGrievance)).all())
    evaluated = 0
    alerts_created = 0
    for g in grievances:
        assessment = assess_grievance_sla(db, g, now=now)
        evaluated += 1
        if create_alert_if_needed(db, assessment) is not None:
            alerts_created += 1
    db.commit()
    return {"evaluated": evaluated, "alerts_created": alerts_created}


def acknowledge_alert(
    db: Session,
    *,
    alert_id: UUID,
    reviewer_id: str | None = None,
    notes: str | None = None,
) -> SLAAlert:
    alert = db.get(SLAAlert, alert_id)
    if alert is None:
        raise LookupError("SLA alert not found.")
    if alert.alert_status != "ACKNOWLEDGED":
        alert.alert_status = "ACKNOWLEDGED"
        db.add(
            OperationalAuditLog(
                grievance_id=alert.grievance_id,
                actor_type="HUMAN_OFFICER",
                actor_id=reviewer_id,
                action="SLA_ALERT_ACKNOWLEDGED",
                policy_reason=notes or "SLA alert acknowledged by officer.",
                related_entity_type="sla_alerts",
                related_entity_id=str(alert.id),
                details={"risk_level": alert.predicted_breach_risk},
            )
        )
        db.commit()
        db.refresh(alert)
    return alert


def get_sla_overview(db: Session, *, now: datetime | None = None) -> SLAOverviewResponse:
    grievances = list(db.scalars(select(OperationalGrievance)).all())
    active = approaching = breached = resolved = unknown = 0
    risk_counts = {"LOW": 0, "MEDIUM": 0, "HIGH": 0, "CRITICAL": 0}

    for g in grievances:
        a = assess_grievance_sla(db, g, now=now)
        risk_counts[a.risk_level] = risk_counts.get(a.risk_level, 0) + 1
        if a.sla_state == "ACTIVE":
            active += 1
        elif a.sla_state == "APPROACHING_DEADLINE":
            approaching += 1
        elif a.sla_state == "BREACHED":
            breached += 1
        elif a.sla_state in CLOSED_STATUSES:
            resolved += 1
        else:
            unknown += 1

    open_alerts = int(
        db.scalar(
            select(func.count()).select_from(SLAAlert).where(SLAAlert.alert_status == "OPEN")
        )
        or 0
    )
    ack_alerts = int(
        db.scalar(
            select(func.count()).select_from(SLAAlert).where(SLAAlert.alert_status == "ACKNOWLEDGED")
        )
        or 0
    )

    return SLAOverviewResponse(
        total_operational=len(grievances),
        active=active,
        approaching_deadline=approaching,
        breached=breached,
        resolved_or_closed=resolved,
        unknown_sla=unknown,
        open_alerts=open_alerts,
        acknowledged_alerts=ack_alerts,
        risk_breakdown=risk_counts,
        model_version=MODEL_VERSION,
    )


def get_department_performance(db: Session) -> list[DepartmentPerformanceItem]:
    rows = db.execute(
        select(
            Grievance.department_id,
            Grievance.submission_date,
            Grievance.resolution_date,
            Grievance.sla_days,
        )
    ).all()

    grouped: dict[str, dict[str, list]] = {}
    for dept_id, sub_date, res_date, sla_days in rows:
        bucket = grouped.setdefault(dept_id, {"all": [], "resolved": [], "breaches": []})
        bucket["all"].append(1)
        if res_date is not None:
            dur = (res_date - sub_date).days
            bucket["resolved"].append(dur)
            if sla_days and sla_days > 0 and dur > sla_days:
                bucket["breaches"].append(1)

    result: list[DepartmentPerformanceItem] = []
    for dept_id in sorted(grouped.keys()):
        b = grouped[dept_id]
        resolved_n = len(b["resolved"])
        sufficient = resolved_n >= MIN_HISTORICAL_SAMPLE
        result.append(
            DepartmentPerformanceItem(
                department_id=dept_id,
                total_historical=len(b["all"]),
                resolved_with_dates=resolved_n,
                avg_resolution_days=(
                    round(sum(b["resolved"]) / resolved_n, 2) if sufficient else None
                ),
                breach_count=len(b["breaches"]),
                breach_rate=(
                    round(len(b["breaches"]) / resolved_n, 4) if sufficient else None
                ),
                sufficient_sample=sufficient,
                note=(
                    None
                    if sufficient
                    else f"Insufficient sample size (n={resolved_n} < {MIN_HISTORICAL_SAMPLE})."
                ),
            )
        )
    return result
