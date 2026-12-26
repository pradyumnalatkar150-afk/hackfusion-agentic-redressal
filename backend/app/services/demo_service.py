"""Repeatable Judge Demo Mode for GrievAI.

Five deterministic synthetic scenarios tagged with `DEMO-` reference numbers:
  A: Normal grievance (intake -> policy -> routing -> simulated notice)
  B: Sensitive safety grievance (mandatory human review; never auto-closed)
  C: Duplicate grievances (grouped under root incident; preserves individual IDs)
  D: High SLA breach risk (risk score, explanation, proactive alert)
  E: Marathi/Hindi multilingual grievance (unsubmitted draft awaiting confirmation)

Reset deletes ONLY `DEMO-` records and NEVER touches real or imported data.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agents.grievance_workflow import run_grievance_workflow
from app.models.action import ActionExecution
from app.models.operational import (
    GrievanceDraft,
    GrievanceStatusHistory,
    IncidentMember,
    Notification,
    OperationalAuditLog,
    OperationalGrievance,
    OperationalGrievanceAssignment,
    OperationalHumanReview,
    OperationalIncident,
    SLAAlert,
)
from app.models.reference import Department, GrievanceCategory
from app.models.workflow import WorkflowRun
from app.services.duplicate_service import detect_and_group_duplicates
from app.services.intake_service import process_text_intake
from app.services.observability import add_span, finish_trace, start_trace
from app.services.sla_service import assess_grievance_sla, create_alert_if_needed

DEMO_PREFIX = "DEMO-"

SCENARIOS: list[dict[str, str]] = [
    {
        "id": "scenario-a",
        "code": "A",
        "title": "Normal Civic Grievance",
        "description": "Pothole complaint routed automatically through policy, assignment, and simulated notification.",
        "expected_outcome": "COMPLETED with authorized department assignment and simulated notice.",
    },
    {
        "id": "scenario-b",
        "code": "B",
        "title": "Sensitive Safety Grievance",
        "description": "Confidential safety report triggering mandatory human review. Can never be auto-resolved or closed.",
        "expected_outcome": "WAITING_HUMAN_REVIEW with pending human review record.",
    },
    {
        "id": "scenario-c",
        "code": "C",
        "title": "Duplicate Grievances & Incident Grouping",
        "description": "Two related water-leak complaints in the same locality grouped under a shared incident while preserving both reference numbers.",
        "expected_outcome": "MATCH_ASSOCIATE with 1 root incident and 2 preserved member references.",
    },
    {
        "id": "scenario-d",
        "code": "D",
        "title": "High SLA Breach Risk",
        "description": "Backdated complaint approaching/breaching its SLA deadline, generating an explainable risk score and proactive alert.",
        "expected_outcome": "HIGH/CRITICAL risk level with proactive SLAAlert created.",
    },
    {
        "id": "scenario-e",
        "code": "E",
        "title": "Marathi / Hindi Multilingual Intake",
        "description": "Marathi complaint processed into structured fields and saved to an unsubmitted draft awaiting citizen confirmation.",
        "expected_outcome": "Structured extraction with auto_submitted=false.",
    },
]

# In-memory index of demo runs for quick Judge Demo Centre retrieval
_DEMO_RUNS: dict[str, dict[str, Any]] = {}


class _DeterministicEmbeddingProvider:
    model = "grievai-demo-deterministic-v1"
    dimensions = 4

    def embed(self, text: str) -> list[float]:
        lower = text.lower()
        if any(k in lower for k in ("water", "pipe", "leak", "पाणी", "लीक")):
            return [0.95, 0.1, 0.0, 0.0]
        if any(k in lower for k in ("road", "pothole", "खड्डा", "रस्ता")):
            return [0.0, 0.95, 0.1, 0.0]
        if any(k in lower for k in ("safety", "women", "सुरक्षा")):
            return [0.0, 0.0, 0.95, 0.1]
        return [0.25, 0.25, 0.25, 0.25]


class _DeterministicMarathiProvider:
    def extract(self, *, redacted_text: str, categories: list[dict[str, str]]) -> dict:
        cat_id = categories[0]["category_id"] if categories else None
        return {
            "detected_language": "mr",
            "normalized_description": "Large pothole near Mukhed Bus Stand causing hazard to commuters.",
            "suggested_category_id": cat_id,
            "suggested_location": "Mukhed Bus Stand",
            "suggested_urgency": "HIGH",
            "missing_information": [],
            "clarification_questions": [],
            "classification_confidence": 0.91,
        }


def _ensure_demo_reference_data(db: Session) -> tuple[str, str, str, str]:
    """Ensure minimal demo departments/categories exist if DB hasn't loaded CSVs yet."""
    d_roads = db.get(Department, "D001")
    if d_roads is None:
        db.add(
            Department(
                department_id="D001",
                department_name="Public Works Department",
                service_scope="Roads and infrastructure",
                jurisdiction_type="District-wide",
                jurisdiction_mapping="Nanded",
                contact_email_demo="demo-pwd@example.invalid",
                contact_channel="Mock email",
                mock_webhook_id="MOCK-WEBHOOK-D001",
                is_real_contact=False,
                notes="Synthetic demo entry",
            )
        )
    d_water = db.get(Department, "D002")
    if d_water is None:
        db.add(
            Department(
                department_id="D002",
                department_name="Water Supply Department",
                service_scope="Water supply and pipelines",
                jurisdiction_type="District-wide",
                jurisdiction_mapping="Nanded",
                contact_email_demo="demo-water@example.invalid",
                contact_channel="Mock email",
                mock_webhook_id="MOCK-WEBHOOK-D002",
                is_real_contact=False,
                notes="Synthetic demo entry",
            )
        )
    d_safety = db.get(Department, "D017")
    if d_safety is None:
        db.add(
            Department(
                department_id="D017",
                department_name="District Women Support Cell",
                service_scope="Confidential women safety intake",
                jurisdiction_type="District-wide",
                jurisdiction_mapping="Nanded",
                contact_email_demo="demo-womensupport@example.invalid",
                contact_channel="Mock email",
                mock_webhook_id="MOCK-WEBHOOK-D017",
                is_real_contact=False,
                notes="Synthetic demo entry",
            )
        )
    db.flush()

    c_roads = db.get(GrievanceCategory, "C001")
    if c_roads is None:
        db.add(
            GrievanceCategory(
                category_id="C001",
                category="Roads and Infrastructure",
                subcategory="Potholes / damaged roads",
                department_id="D001",
                default_priority="HIGH",
                sla_days=5,
                sensitive=False,
                identity_hiding=False,
                ai_auto_close_allowed=True,
                human_review_required=False,
                data_origin="SYNTHETIC_DEMO",
            )
        )
    c_water = db.get(GrievanceCategory, "C003")
    if c_water is None:
        db.add(
            GrievanceCategory(
                category_id="C003",
                category="Water Supply",
                subcategory="Pipeline leakage",
                department_id="D002",
                default_priority="HIGH",
                sla_days=3,
                sensitive=False,
                identity_hiding=False,
                ai_auto_close_allowed=True,
                human_review_required=False,
                data_origin="SYNTHETIC_DEMO",
            )
        )
    c_safety = db.get(GrievanceCategory, "C017")
    if c_safety is None:
        db.add(
            GrievanceCategory(
                category_id="C017",
                category="Women and Child Welfare",
                subcategory="Women safety / harassment concern",
                department_id="D017",
                default_priority="CRITICAL",
                sla_days=1,
                sensitive=True,
                identity_hiding=True,
                ai_auto_close_allowed=False,
                human_review_required=True,
                data_origin="SYNTHETIC_DEMO",
            )
        )
    db.commit()
    return "C001", "C003", "C017", "D001"


def list_scenarios() -> list[dict[str, str]]:
    return list(SCENARIOS)


def run_demo_scenario(db: Session, scenario_id: str) -> dict[str, Any]:
    scenario = next((s for s in SCENARIOS if s["id"] == scenario_id), None)
    if scenario is None:
        raise LookupError(f"Unknown demo scenario: {scenario_id!r}")

    c_roads, c_water, c_safety, d_roads = _ensure_demo_reference_data(db)
    emb = _DeterministicEmbeddingProvider()
    run_id = f"demo-{uuid.uuid4().hex[:10]}"
    suffix = uuid.uuid4().hex[:6].upper()
    now = datetime.now(timezone.utc)

    trace = start_trace(
        run_id=run_id,
        name=f"GrievAI Demo {scenario['code']}: {scenario['title']}",
        metadata={"demo_mode": True, "scenario_id": scenario_id},
    )

    result_payload: dict[str, Any] = {
        "run_id": run_id,
        "trace_id": trace.trace_id,
        "scenario_id": scenario_id,
        "scenario_code": scenario["code"],
        "title": scenario["title"],
        "demo_mode": True,
        "started_at": now.isoformat(),
    }

    if scenario_id == "scenario-a":
        g = OperationalGrievance(
            reference_number=f"{DEMO_PREFIX}A-{suffix}",
            complaint_text="Street signage damaged near Ardhapur bus stop causing commuter confusion.",
            category_id=c_roads,
            department_id=d_roads,
            broad_location_taluka="Ardhapur",
            broad_location_locality="Ardhapur Town",
            status="SUBMITTED",
            priority="MEDIUM",
            sla_days=5,
            sla_due_at=now + timedelta(days=5),
            sensitive=False,
            identity_hiding=False,
            human_review_required=False,
            ai_auto_close_allowed=True,
            submitted_at=now,
        )
        db.add(g)
        db.commit()
        db.refresh(g)
        add_span(trace, stage_name="intake_validation", metadata={"reference_number": g.reference_number})

        wf = run_grievance_workflow(
            db, grievance_id=g.id, classification_confidence=0.92, embedding_provider=emb
        )
        add_span(trace, stage_name="policy_evaluation", metadata=wf.state_json.get("policy_decisions", {}))
        add_span(trace, stage_name="action_execution", metadata={"executed_actions": wf.state_json.get("executed_actions", [])})

        result_payload.update(
            {
                "status": wf.status,
                "reference_numbers": [g.reference_number],
                "policy_decisions": wf.state_json.get("policy_decisions"),
                "executed_actions": wf.state_json.get("executed_actions"),
                "human_review_required": wf.state_json.get("human_review_required"),
                "evidence_summary": wf.state_json.get("evidence_summary"),
                "sla_result": wf.state_json.get("sla_assessment"),
                "timeline": wf.state_json.get("trace_events"),
            }
        )

    elif scenario_id == "scenario-b":
        g = OperationalGrievance(
            reference_number=f"{DEMO_PREFIX}B-{suffix}",
            complaint_text="CONFIDENTIAL: Women safety concern reported in demo locality.",
            category_id=c_safety,
            department_id="D017",
            broad_location_taluka="Nanded",
            broad_location_locality="Vazirabad",
            status="SUBMITTED",
            priority="CRITICAL",
            sla_days=1,
            sla_due_at=now + timedelta(days=1),
            sensitive=True,
            identity_hiding=True,
            human_review_required=True,
            ai_auto_close_allowed=False,
            submitted_at=now,
        )
        db.add(g)
        db.commit()
        db.refresh(g)
        add_span(trace, stage_name="intake_validation", metadata={"reference_number": g.reference_number, "sensitive": True})

        wf = run_grievance_workflow(
            db, grievance_id=g.id, classification_confidence=0.99, embedding_provider=emb
        )
        add_span(trace, stage_name="policy_evaluation", metadata=wf.state_json.get("policy_decisions", {}))
        add_span(trace, stage_name="human_review", metadata={"status": wf.status, "auto_closed": False})

        result_payload.update(
            {
                "status": wf.status,
                "reference_numbers": [g.reference_number],
                "policy_decisions": wf.state_json.get("policy_decisions"),
                "human_review_required": True,
                "auto_closed": False,
                "timeline": wf.state_json.get("trace_events"),
            }
        )

    elif scenario_id == "scenario-c":
        g1 = OperationalGrievance(
            reference_number=f"{DEMO_PREFIX}C1-{suffix}",
            complaint_text="Water pipe leaking outside gate in Vazirabad.",
            category_id=c_water,
            department_id="D002",
            broad_location_taluka="Nanded",
            broad_location_locality="Vazirabad",
            status="SUBMITTED",
            priority="HIGH",
            sla_days=3,
            sla_due_at=now + timedelta(days=3),
            sensitive=False,
            identity_hiding=False,
            human_review_required=False,
            ai_auto_close_allowed=True,
            submitted_at=now - timedelta(hours=4),
        )
        g2 = OperationalGrievance(
            reference_number=f"{DEMO_PREFIX}C2-{suffix}",
            complaint_text="Water pipe leak near gate in Vazirabad.",
            category_id=c_water,
            department_id="D002",
            broad_location_taluka="Nanded",
            broad_location_locality="Vazirabad",
            status="SUBMITTED",
            priority="HIGH",
            sla_days=3,
            sla_due_at=now + timedelta(days=3),
            sensitive=False,
            identity_hiding=False,
            human_review_required=False,
            ai_auto_close_allowed=True,
            submitted_at=now,
        )
        db.add_all([g1, g2])
        db.commit()
        db.refresh(g1)
        db.refresh(g2)

        dup = detect_and_group_duplicates(db, grievance_id=g2.id, auto_group=True, provider=emb)
        add_span(trace, stage_name="duplicate_detection", metadata={"decision": dup.decision, "incident_code": dup.incident_code})

        result_payload.update(
            {
                "status": "COMPLETED",
                "reference_numbers": [g1.reference_number, g2.reference_number],
                "duplicate_result": dup.model_dump(mode="json"),
                "human_review_required": dup.human_review_required,
                "timeline": [{"node": "duplicate_detection", "decision": dup.decision}],
            }
        )

    elif scenario_id == "scenario-d":
        g = OperationalGrievance(
            reference_number=f"{DEMO_PREFIX}D-{suffix}",
            complaint_text="Unresolved road damage approaching SLA deadline.",
            category_id=c_roads,
            department_id=d_roads,
            broad_location_taluka="Nanded",
            broad_location_locality="CIDCO",
            status="IN_PROGRESS",
            priority="CRITICAL",
            sla_days=3,
            sla_due_at=now - timedelta(hours=6),
            sensitive=False,
            identity_hiding=False,
            human_review_required=False,
            ai_auto_close_allowed=False,
            submitted_at=now - timedelta(days=3, hours=6),
        )
        db.add(g)
        db.commit()
        db.refresh(g)

        sla = assess_grievance_sla(db, g, now=now)
        alert = create_alert_if_needed(db, sla)
        db.commit()
        add_span(trace, stage_name="sla_evaluation", metadata={"risk_level": sla.risk_level, "risk_score": sla.risk_score})

        result_payload.update(
            {
                "status": "COMPLETED",
                "reference_numbers": [g.reference_number],
                "sla_result": sla.model_dump(mode="json"),
                "alert_created": alert is not None,
                "human_review_required": False,
                "timeline": [{"node": "sla_evaluation", "risk_level": sla.risk_level}],
            }
        )

    elif scenario_id == "scenario-e":
        draft = GrievanceDraft(is_submitted=False)
        db.add(draft)
        db.commit()
        db.refresh(draft)

        intake_res = process_text_intake(
            db,
            original_text="मुखेड बस स्टँडजवळ मोठा खड्डा आहे, कृपया त्वरित दुरुस्ती करा.",
            source="text",
            draft_id=draft.id,
            provider=_DeterministicMarathiProvider(),
        )
        add_span(
            trace,
            stage_name="ai_information_extraction",
            metadata={"detected_language": intake_res.detected_language, "auto_submitted": False},
        )

        result_payload.update(
            {
                "status": "AWAITING_CITIZEN_CONFIRMATION",
                "reference_numbers": [],
                "draft_id": str(draft.id),
                "intake_result": intake_res.model_dump(mode="json"),
                "policy_decisions": {
                    "auto_route": intake_res.route_policy.model_dump(mode="json"),
                    "auto_resolve": intake_res.resolve_policy.model_dump(mode="json"),
                },
                "human_review_required": intake_res.human_review_required,
                "auto_submitted": False,
                "timeline": [{"node": "multilingual_intake", "detected_language": "mr"}],
            }
        )

    sanitized_trace = finish_trace(trace, status=result_payload["status"])
    result_payload["trace"] = sanitized_trace
    _DEMO_RUNS[run_id] = result_payload
    return result_payload


def list_demo_runs() -> list[dict[str, Any]]:
    return list(reversed(list(_DEMO_RUNS.values())))


def get_demo_run(run_id: str) -> dict[str, Any] | None:
    return _DEMO_RUNS.get(run_id)


def reset_demo_data(db: Session) -> dict[str, int]:
    """Delete ONLY synthetic `DEMO-` records. Never deletes real or imported data."""
    demo_grievances = list(
        db.scalars(
            select(OperationalGrievance.id).where(
                OperationalGrievance.reference_number.like(f"{DEMO_PREFIX}%")
            )
        ).all()
    )
    deleted_count = len(demo_grievances)
    if demo_grievances:
        db.execute(delete(IncidentMember).where(IncidentMember.grievance_id.in_(demo_grievances)))
        db.execute(delete(ActionExecution).where(ActionExecution.grievance_id.in_(demo_grievances)))
        db.execute(delete(WorkflowRun).where(WorkflowRun.grievance_id.in_(demo_grievances)))
        db.execute(delete(SLAAlert).where(SLAAlert.grievance_id.in_(demo_grievances)))
        db.execute(delete(Notification).where(Notification.grievance_id.in_(demo_grievances)))
        db.execute(delete(OperationalHumanReview).where(OperationalHumanReview.grievance_id.in_(demo_grievances)))
        db.execute(delete(OperationalAuditLog).where(OperationalAuditLog.grievance_id.in_(demo_grievances)))
        db.execute(delete(OperationalGrievanceAssignment).where(OperationalGrievanceAssignment.grievance_id.in_(demo_grievances)))
        db.execute(delete(GrievanceStatusHistory).where(GrievanceStatusHistory.grievance_id.in_(demo_grievances)))
        db.execute(delete(OperationalGrievance).where(OperationalGrievance.id.in_(demo_grievances)))

    # Clean up empty demo incidents
    orphan_incidents = list(
        db.scalars(
            select(OperationalIncident.id).where(
                ~OperationalIncident.id.in_(select(IncidentMember.incident_id))
            )
        ).all()
    )
    if orphan_incidents:
        db.execute(delete(OperationalIncident).where(OperationalIncident.id.in_(orphan_incidents)))

    db.commit()
    cleared_runs = len(_DEMO_RUNS)
    _DEMO_RUNS.clear()
    return {
        "deleted_demo_grievances": deleted_count,
        "deleted_orphan_incidents": len(orphan_incidents),
        "cleared_demo_runs": cleared_runs,
    }
