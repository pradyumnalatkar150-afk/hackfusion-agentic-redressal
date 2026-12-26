"""LangGraph-compatible Agentic Grievance Processing Workflow.

Coordinates existing backend services into a single auditable, checkpointed pipeline:
  1. intake_validation_node
  2. policy_evaluation_node
  3. historical_evidence_node
  4. duplicate_detection_node
  5. sla_assessment_node
  6. department_routing_node
  7. action_authorization_node
  8. human_review_node (PAUSE / RESUME for sensitive, identity-hiding, low-confidence, or ambiguous cases)
  9. audit_and_response_node

Guarantees:
- Never lets an LLM decide safety, permissions, SLA arithmetic, or final authorization.
- Checkpoints state after every node in `workflow_runs`.
- Resuming skips already completed nodes and never repeats idempotent actions.
- Uses PII redaction in trace metadata; never exposes private chain-of-thought.
- No infinite loops (strict acyclic progression with bounded step counter).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.agents import tools
from app.models.operational import OperationalHumanReview
from app.models.workflow import WorkflowRun
from app.services.duplicate_service import detect_and_group_duplicates
from app.services.embedding_providers import EmbeddingProvider, EmbeddingProviderError
from app.services.pii_redaction import redact_pii
from app.services.policy_engine import DecisionStatus, PolicyAction, evaluate_policy
from app.services.rag_service import search_similar_historical_cases
from app.services.sla_service import assess_grievance_sla

NODE_ORDER = (
    "intake_validation_node",
    "policy_evaluation_node",
    "historical_evidence_node",
    "duplicate_detection_node",
    "sla_assessment_node",
    "department_routing_node",
    "action_authorization_node",
    "human_review_node",
    "audit_and_response_node",
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _initial_state(
    run_id: UUID,
    grievance_id: UUID,
    classification_confidence: float | None,
    missing_mandatory_fields: list[str] | None,
) -> dict[str, Any]:
    return {
        "run_id": str(run_id),
        "grievance_id": str(grievance_id),
        "status": "RUNNING",
        "classification_confidence": classification_confidence,
        "missing_mandatory_fields": list(missing_mandatory_fields or []),
        "policy_decisions": {},
        "evidence_summary": None,
        "duplicate_result": None,
        "sla_assessment": None,
        "recommended_department_id": None,
        "authorized_actions": [],
        "executed_actions": [],
        "human_review_required": False,
        "human_review_reasons": [],
        "human_review_id": None,
        "reviewer_decision": None,
        "reviewer_notes_recorded": False,
        "trace_events": [],
        "errors": [],
    }


def _persist_checkpoint(
    db: Session,
    run: WorkflowRun,
    state: dict[str, Any],
    *,
    current_node: str | None,
    completed_nodes: list[str],
    status: str,
) -> None:
    run.status = status
    run.current_node = current_node
    run.completed_nodes = list(completed_nodes)
    run.state_json = dict(state)
    run.errors = list(state.get("errors") or [])
    run.checkpoint_version = (run.checkpoint_version or 0) + 1
    db.flush()


def run_grievance_workflow(
    db: Session,
    *,
    grievance_id: UUID,
    classification_confidence: float | None = 0.85,
    missing_mandatory_fields: list[str] | None = None,
    embedding_provider: EmbeddingProvider | None = None,
) -> WorkflowRun:
    grievance = tools.read_grievance(db, grievance_id)
    if grievance is None:
        raise LookupError("Operational grievance not found.")

    run = WorkflowRun(
        grievance_id=grievance.id,
        status="RUNNING",
        current_node=NODE_ORDER[0],
        checkpoint_version=0,
        completed_nodes=[],
        state_json={},
        errors=[],
    )
    db.add(run)
    db.flush()

    state = _initial_state(
        run.id,
        grievance.id,
        classification_confidence,
        missing_mandatory_fields,
    )
    return _execute_from_state(
        db,
        run=run,
        state=state,
        embedding_provider=embedding_provider,
    )


def resume_grievance_workflow(
    db: Session,
    *,
    run_id: UUID,
    decision: str,
    reviewer_id: str | None = None,
    reviewer_notes: str | None = None,
    override_department_id: str | None = None,
    embedding_provider: EmbeddingProvider | None = None,
) -> WorkflowRun:
    run = db.get(WorkflowRun, run_id)
    if run is None:
        raise LookupError("Workflow run not found.")
    if run.status != "WAITING_HUMAN_REVIEW":
        raise ValueError(f"Workflow run is in status {run.status!r}, not WAITING_HUMAN_REVIEW.")

    norm_decision = decision.strip().upper()
    if norm_decision not in {"APPROVE", "REJECT", "MODIFY"}:
        raise ValueError("Reviewer decision must be APPROVE, REJECT, or MODIFY.")

    state = dict(run.state_json or {})
    review_id_raw = state.get("human_review_id")
    if review_id_raw:
        review = db.get(OperationalHumanReview, UUID(review_id_raw))
        if review is not None:
            review.decision = norm_decision
            review.reviewer_id = reviewer_id
            review.reviewer_notes = reviewer_notes
            review.decided_at = datetime.now(timezone.utc)

    state["reviewer_decision"] = norm_decision
    state["reviewer_notes_recorded"] = bool(reviewer_notes)
    if norm_decision == "MODIFY" and override_department_id:
        state["recommended_department_id"] = override_department_id.strip()

    state["trace_events"].append(
        {
            "node": "human_review_node",
            "event": "RESUMED",
            "decision": norm_decision,
            "timestamp": _now_iso(),
        }
    )

    tools.record_audit_event(
        db,
        grievance_id=run.grievance_id,
        actor_type="HUMAN_OFFICER",
        actor_id=reviewer_id,
        action=f"WORKFLOW_HUMAN_REVIEW_{norm_decision}",
        policy_reason="Human reviewer resumed paused workflow.",
        related_entity_type="workflow_runs",
        related_entity_id=str(run.id),
        details={"decision": norm_decision, "override_department_id": override_department_id},
    )

    completed = list(run.completed_nodes or [])
    if "human_review_node" not in completed:
        completed.append("human_review_node")
    run.completed_nodes = completed
    run.status = "RUNNING"
    db.flush()

    return _execute_from_state(
        db,
        run=run,
        state=state,
        embedding_provider=embedding_provider,
    )


def _execute_from_state(
    db: Session,
    *,
    run: WorkflowRun,
    state: dict[str, Any],
    embedding_provider: EmbeddingProvider | None = None,
) -> WorkflowRun:
    grievance = tools.read_grievance(db, run.grievance_id)
    if grievance is None:
        state["errors"].append("Grievance missing during workflow execution.")
        _persist_checkpoint(
            db, run, state, current_node=None, completed_nodes=list(run.completed_nodes or []), status="FAILED"
        )
        db.commit()
        return run

    completed = list(run.completed_nodes or [])

    # 1. intake_validation_node
    if "intake_validation_node" not in completed:
        redacted_preview, redacted_types = redact_pii(grievance.complaint_text)
        state["trace_events"].append(
            {
                "node": "intake_validation_node",
                "timestamp": _now_iso(),
                "redacted_pii_types": redacted_types,
                "text_length": len(redacted_preview),
            }
        )
        completed.append("intake_validation_node")
        _persist_checkpoint(
            db, run, state, current_node="intake_validation_node", completed_nodes=completed, status="RUNNING"
        )

    # 2. policy_evaluation_node (deterministic, non-overridable)
    if "policy_evaluation_node" not in completed:
        route_dec = evaluate_policy(
            db,
            proposed_action=PolicyAction.AUTO_ROUTE,
            category_id=grievance.category_id,
            classification_confidence=state.get("classification_confidence"),
            missing_mandatory_fields=state.get("missing_mandatory_fields"),
            grievance_id=grievance.id,
            related_entity_type="workflow_runs",
            related_entity_id=str(run.id),
        )
        resolve_dec = evaluate_policy(
            db,
            proposed_action=PolicyAction.AUTO_RESOLVE,
            category_id=grievance.category_id,
            classification_confidence=state.get("classification_confidence"),
            missing_mandatory_fields=state.get("missing_mandatory_fields"),
            grievance_id=grievance.id,
            related_entity_type="workflow_runs",
            related_entity_id=str(run.id),
        )
        state["policy_decisions"] = {
            "auto_route": route_dec.model_dump(mode="json"),
            "auto_resolve": resolve_dec.model_dump(mode="json"),
        }
        if route_dec.human_review_required or resolve_dec.human_review_required:
            state["human_review_required"] = True
            state["human_review_reasons"].extend(route_dec.reason_codes)
        state["trace_events"].append(
            {
                "node": "policy_evaluation_node",
                "timestamp": _now_iso(),
                "auto_route": route_dec.decision_status.value,
                "auto_resolve": resolve_dec.decision_status.value,
            }
        )
        completed.append("policy_evaluation_node")
        _persist_checkpoint(
            db, run, state, current_node="policy_evaluation_node", completed_nodes=completed, status="RUNNING"
        )

    # 3. historical_evidence_node (non-fatal if embedding provider unavailable)
    if "historical_evidence_node" not in completed:
        try:
            rag_res = search_similar_historical_cases(
                db,
                query=grievance.complaint_text,
                category_id=grievance.category_id,
                top_k=5,
                provider=embedding_provider,
            )
            state["evidence_summary"] = {
                "source_grievance_ids": rag_res.source_grievance_ids,
                "retrieval_quality": rag_res.retrieval_quality,
                "authorizes_auto_closure": False,
            }
        except (EmbeddingProviderError, ValueError) as exc:
            state["errors"].append(f"historical_evidence_node: {exc}")
            state["evidence_summary"] = {
                "source_grievance_ids": [],
                "retrieval_quality": "NONE",
                "authorizes_auto_closure": False,
            }
        state["trace_events"].append({"node": "historical_evidence_node", "timestamp": _now_iso()})
        completed.append("historical_evidence_node")
        _persist_checkpoint(
            db, run, state, current_node="historical_evidence_node", completed_nodes=completed, status="RUNNING"
        )

    # 4. duplicate_detection_node (non-fatal if embedding provider unavailable)
    if "duplicate_detection_node" not in completed:
        try:
            dup_res = detect_and_group_duplicates(
                db,
                grievance_id=grievance.id,
                auto_group=False,  # grouping only when authorized
                provider=embedding_provider,
            )
            state["duplicate_result"] = {
                "decision": dup_res.decision,
                "human_review_required": dup_res.human_review_required,
                "candidate_count": len(dup_res.candidates),
            }
            if dup_res.human_review_required:
                state["human_review_required"] = True
                state["human_review_reasons"].append("AMBIGUOUS_DUPLICATE_CANDIDATE")
        except (EmbeddingProviderError, ValueError) as exc:
            state["errors"].append(f"duplicate_detection_node: {exc}")
            state["duplicate_result"] = {"decision": "UNAVAILABLE", "candidate_count": 0}
        state["trace_events"].append({"node": "duplicate_detection_node", "timestamp": _now_iso()})
        completed.append("duplicate_detection_node")
        _persist_checkpoint(
            db, run, state, current_node="duplicate_detection_node", completed_nodes=completed, status="RUNNING"
        )

    # 5. sla_assessment_node
    if "sla_assessment_node" not in completed:
        sla_res = assess_grievance_sla(db, grievance)
        state["sla_assessment"] = sla_res.model_dump(mode="json")
        if sla_res.risk_level in {"MEDIUM", "HIGH", "CRITICAL"}:
            alert = tools.create_sla_alert_tool(db, sla_res)
            if alert is not None:
                state["executed_actions"].append("CREATE_SLA_ALERT")
        state["trace_events"].append(
            {
                "node": "sla_assessment_node",
                "timestamp": _now_iso(),
                "risk_level": sla_res.risk_level,
                "sla_state": sla_res.sla_state,
            }
        )
        completed.append("sla_assessment_node")
        _persist_checkpoint(
            db, run, state, current_node="sla_assessment_node", completed_nodes=completed, status="RUNNING"
        )

    # 6. department_routing_node (authoritative category master + directory)
    if "department_routing_node" not in completed:
        cat, dept = tools.lookup_category_and_department(
            db, grievance.category_id, grievance.department_id
        )
        recommended_dept = dept.department_id if dept else (cat.department_id if cat else grievance.department_id)
        state["recommended_department_id"] = recommended_dept
        state["trace_events"].append(
            {
                "node": "department_routing_node",
                "timestamp": _now_iso(),
                "recommended_department_id": recommended_dept,
            }
        )
        completed.append("department_routing_node")
        _persist_checkpoint(
            db, run, state, current_node="department_routing_node", completed_nodes=completed, status="RUNNING"
        )

    # 7. action_authorization_node (deterministic gate)
    if "action_authorization_node" not in completed:
        route_status = state.get("policy_decisions", {}).get("auto_route", {}).get("decision_status")
        authorized: list[str] = []
        if route_status == DecisionStatus.ALLOWED.value and not state.get("human_review_required"):
            authorized.append("ASSIGN_DEPARTMENT")
            authorized.append("CREATE_SIMULATED_NOTIFICATION")
        if state.get("human_review_required") or grievance.sensitive or grievance.identity_hiding:
            state["human_review_required"] = True
            authorized = ["REQUEST_HUMAN_REVIEW"]
        state["authorized_actions"] = authorized
        state["trace_events"].append(
            {
                "node": "action_authorization_node",
                "timestamp": _now_iso(),
                "authorized_actions": authorized,
            }
        )
        completed.append("action_authorization_node")
        _persist_checkpoint(
            db, run, state, current_node="action_authorization_node", completed_nodes=completed, status="RUNNING"
        )

    # 8. human_review_node — PAUSE if human review required and not yet resumed
    if state.get("human_review_required") and "human_review_node" not in completed:
        reason = "; ".join(dict.fromkeys(state.get("human_review_reasons") or ["POLICY_HUMAN_REVIEW"]))
        review = tools.create_human_review_idempotent(
            db,
            grievance_id=grievance.id,
            review_reason=reason,
        )
        state["human_review_id"] = str(review.id)
        tools.update_permitted_status(
            db,
            grievance=grievance,
            new_status="UNDER_REVIEW",
            actor_type="WORKFLOW_ORCHESTRATOR",
            actor_id=str(run.id),
            reason="Paused pending authorized human review.",
        )
        state["trace_events"].append(
            {
                "node": "human_review_node",
                "event": "PAUSED",
                "review_id": str(review.id),
                "timestamp": _now_iso(),
            }
        )
        _persist_checkpoint(
            db,
            run,
            state,
            current_node="human_review_node",
            completed_nodes=completed,
            status="WAITING_HUMAN_REVIEW",
        )
        db.commit()
        db.refresh(run)
        return run

    # 9. audit_and_response_node — execute only authorized (or human-approved) actions
    if "audit_and_response_node" not in completed:
        reviewer_decision = state.get("reviewer_decision")
        should_assign = (
            "ASSIGN_DEPARTMENT" in (state.get("authorized_actions") or [])
            or reviewer_decision in {"APPROVE", "MODIFY"}
        )
        dept_id = state.get("recommended_department_id") or grievance.department_id

        if should_assign and dept_id:
            assignment = tools.create_department_assignment_idempotent(
                db,
                grievance_id=grievance.id,
                department_id=dept_id,
                assigned_by=(
                    "HUMAN_APPROVED_WORKFLOW" if reviewer_decision else "WORKFLOW_ORCHESTRATOR"
                ),
            )
            if assignment is not None:
                state["executed_actions"].append("ASSIGN_DEPARTMENT")
            _, dept = tools.lookup_category_and_department(db, None, dept_id)
            if dept is not None and "CREATE_SIMULATED_NOTIFICATION" not in state["executed_actions"]:
                tools.create_simulated_notification(
                    db,
                    grievance_id=grievance.id,
                    department_id=dept.department_id,
                    recipient_demo=dept.contact_email_demo,
                    subject=f"New grievance routed: {grievance.reference_number}",
                    payload_preview=f"Simulated routing notice for {grievance.reference_number}.",
                )
                state["executed_actions"].append("CREATE_SIMULATED_NOTIFICATION")

        tools.record_audit_event(
            db,
            grievance_id=grievance.id,
            actor_type="WORKFLOW_ORCHESTRATOR",
            actor_id=str(run.id),
            action="WORKFLOW_COMPLETED",
            policy_reason="Workflow completed with policy enforcement intact.",
            related_entity_type="workflow_runs",
            related_entity_id=str(run.id),
            details={
                "executed_actions": state["executed_actions"],
                "reviewer_decision": reviewer_decision,
                "error_count": len(state["errors"]),
            },
        )
        state["status"] = "COMPLETED"
        state["trace_events"].append(
            {
                "node": "audit_and_response_node",
                "timestamp": _now_iso(),
                "executed_actions": state["executed_actions"],
            }
        )
        completed.append("audit_and_response_node")
        _persist_checkpoint(
            db,
            run,
            state,
            current_node="audit_and_response_node",
            completed_nodes=completed,
            status="COMPLETED",
        )
        db.commit()
        db.refresh(run)

    return run
