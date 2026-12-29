"""Real LangGraph StateGraph Agentic Grievance Processing Workflow (Part 2).

Coordinates existing backend services into a single 11-node, auditable,
durably checkpointed LangGraph StateGraph:

  1. intake_validation_node        — PII redaction & missing mandatory field checks
  2. classification_node           — Backend-derived classification confidence validation
  3. category_master_lookup_node   — Authoritative Category Master & Department lookup
  4. rag_evidence_retrieval_node   — Top-k historical evidence retrieval (never authorizes closure)
  5. duplicate_detection_node      — Semantic + metadata duplicate detection
  6. policy_evaluation_node        — Deterministic, non-overridable policy gate
  7. sla_assessment_node           — Official SLA deadline, risk level, proactive alert
  8. department_routing_node       — Authoritative department & default_assignee routing
  9. action_authorization_node     — Final deterministic authorization of proposed actions
 10. human_review_node             — Conditional pause/resume for sensitive/uncertain cases
 11. audit_and_response_node       — Executes authorized actions via centralized action_executor

Guarantees:
- Uses a real `langgraph.graph.StateGraph` with typed state and conditional edges.
- Never lets an LLM decide safety, permissions, SLA arithmetic, or final authorization.
- Persists durable checkpoints in PostgreSQL `workflow_runs` after every node.
- Routes all mutations through `action_executor.execute_action` with idempotency keys.
- Resuming skips already completed nodes and never repeats idempotent actions.
- Uses PII redaction in trace metadata; never exposes private chain-of-thought.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.agents import tools
from app.models.operational import OperationalHumanReview
from app.models.workflow import WorkflowRun
from app.services.action_executor import execute_action
from app.services.duplicate_service import detect_and_group_duplicates
from app.services.embedding_providers import EmbeddingProvider, EmbeddingProviderError
from app.services.observability import add_span, finish_trace, start_trace
from app.services.pii_redaction import redact_pii
from app.services.policy_engine import DecisionStatus, PolicyAction, evaluate_policy
from app.services.rag_service import search_similar_historical_cases
from app.services.sla_service import assess_grievance_sla

NODE_ORDER = (
    "intake_validation_node",
    "classification_node",
    "category_master_lookup_node",
    "rag_evidence_retrieval_node",
    "duplicate_detection_node",
    "policy_evaluation_node",
    "sla_assessment_node",
    "department_routing_node",
    "action_authorization_node",
    "human_review_node",
    "audit_and_response_node",
)

LOW_CONFIDENCE_THRESHOLD = 0.70


class GrievanceGraphState(TypedDict, total=False):
    run_id: str
    grievance_id: str
    status: str
    classification_confidence: float | None
    classification_source: str
    missing_mandatory_fields: list[str]
    category_found: bool
    category_sensitive: bool
    category_identity_hiding: bool
    category_auto_resolution_allowed: bool
    category_default_assignee: str | None
    department_found: bool
    policy_decisions: dict[str, Any]
    evidence_summary: dict[str, Any] | None
    duplicate_result: dict[str, Any] | None
    sla_assessment: dict[str, Any] | None
    recommended_department_id: str | None
    recommended_assignee: str | None
    authorized_actions: list[str]
    executed_actions: list[str]
    action_execution_ids: list[str]
    human_review_required: bool
    human_review_reasons: list[str]
    human_review_id: str | None
    reviewer_decision: str | None
    reviewer_notes_recorded: bool
    completed_nodes: list[str]
    trace_events: list[dict[str, Any]]
    errors: list[str]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _initial_state(
    run_id: UUID,
    grievance_id: UUID,
    classification_confidence: float | None,
    missing_mandatory_fields: list[str] | None,
) -> GrievanceGraphState:
    return {
        "run_id": str(run_id),
        "grievance_id": str(grievance_id),
        "status": "RUNNING",
        "classification_confidence": classification_confidence,
        "classification_source": "backend_supplied" if classification_confidence is not None else "missing",
        "missing_mandatory_fields": list(missing_mandatory_fields or []),
        "category_found": False,
        "category_sensitive": False,
        "category_identity_hiding": False,
        "category_auto_resolution_allowed": False,
        "category_default_assignee": None,
        "department_found": False,
        "policy_decisions": {},
        "evidence_summary": None,
        "duplicate_result": None,
        "sla_assessment": None,
        "recommended_department_id": None,
        "recommended_assignee": None,
        "authorized_actions": [],
        "executed_actions": [],
        "action_execution_ids": [],
        "human_review_required": False,
        "human_review_reasons": [],
        "human_review_id": None,
        "reviewer_decision": None,
        "reviewer_notes_recorded": False,
        "completed_nodes": [],
        "trace_events": [],
        "errors": [],
    }


def _persist_checkpoint(
    db: Session,
    run: WorkflowRun,
    state: GrievanceGraphState,
    *,
    current_node: str | None,
    status: str,
) -> None:
    completed = list(state.get("completed_nodes") or [])
    run.status = status
    run.current_node = current_node
    run.completed_nodes = completed
    run.state_json = dict(state)
    run.errors = list(state.get("errors") or [])
    run.checkpoint_version = (run.checkpoint_version or 0) + 1
    db.flush()


def _mark_done(state: GrievanceGraphState, node_name: str) -> list[str]:
    completed = list(state.get("completed_nodes") or [])
    if node_name not in completed:
        completed.append(node_name)
    return completed


def _build_graph(
    db: Session,
    run: WorkflowRun,
    embedding_provider: EmbeddingProvider | None = None,
):
    """Build and compile the real 11-node LangGraph StateGraph bound to the active DB session."""

    def intake_validation_node(state: GrievanceGraphState) -> GrievanceGraphState:
        if "intake_validation_node" in (state.get("completed_nodes") or []):
            return state
        grievance = tools.read_grievance(db, UUID(state["grievance_id"]))
        if grievance is None:
            errs = list(state.get("errors") or []) + ["Grievance missing during intake validation."]
            return {**state, "errors": errs, "status": "FAILED"}
        redacted_preview, redacted_types = redact_pii(grievance.complaint_text)
        traces = list(state.get("trace_events") or []) + [
            {
                "node": "intake_validation_node",
                "timestamp": _now_iso(),
                "redacted_pii_types": redacted_types,
                "text_length": len(redacted_preview),
                "missing_field_count": len(state.get("missing_mandatory_fields") or []),
            }
        ]
        next_state: GrievanceGraphState = {
            **state,
            "trace_events": traces,
            "completed_nodes": _mark_done(state, "intake_validation_node"),
        }
        _persist_checkpoint(db, run, next_state, current_node="intake_validation_node", status="RUNNING")
        return next_state

    def classification_node(state: GrievanceGraphState) -> GrievanceGraphState:
        if "classification_node" in (state.get("completed_nodes") or []):
            return state
        conf = state.get("classification_confidence")
        reasons = list(state.get("human_review_reasons") or [])
        hr_required = bool(state.get("human_review_required"))
        source = state.get("classification_source") or "backend_verified"
        if conf is None or conf < 0.0 or conf > 1.0:
            conf = 0.0
            source = "missing_or_invalid_confidence"
            hr_required = True
            reasons.append("MISSING_CLASSIFICATION_CONFIDENCE")
        elif conf < LOW_CONFIDENCE_THRESHOLD:
            hr_required = True
            reasons.append("LOW_CLASSIFICATION_CONFIDENCE")

        traces = list(state.get("trace_events") or []) + [
            {
                "node": "classification_node",
                "timestamp": _now_iso(),
                "confidence": conf,
                "source": source,
            }
        ]
        next_state: GrievanceGraphState = {
            **state,
            "classification_confidence": conf,
            "classification_source": source,
            "human_review_required": hr_required,
            "human_review_reasons": reasons,
            "trace_events": traces,
            "completed_nodes": _mark_done(state, "classification_node"),
        }
        _persist_checkpoint(db, run, next_state, current_node="classification_node", status="RUNNING")
        return next_state

    def category_master_lookup_node(state: GrievanceGraphState) -> GrievanceGraphState:
        if "category_master_lookup_node" in (state.get("completed_nodes") or []):
            return state
        grievance = tools.read_grievance(db, UUID(state["grievance_id"]))
        cat, dept = tools.lookup_category_and_department(
            db,
            grievance.category_id if grievance else None,
            grievance.department_id if grievance else None,
        )
        reasons = list(state.get("human_review_reasons") or [])
        hr_required = bool(state.get("human_review_required"))
        if cat is None:
            hr_required = True
            reasons.append("CATEGORY_MASTER_NOT_FOUND")
        elif cat.sensitive or cat.identity_hiding:
            hr_required = True
            if cat.sensitive:
                reasons.append("CATEGORY_SENSITIVE")
            if cat.identity_hiding:
                reasons.append("CATEGORY_IDENTITY_HIDING")

        traces = list(state.get("trace_events") or []) + [
            {
                "node": "category_master_lookup_node",
                "timestamp": _now_iso(),
                "category_found": cat is not None,
                "department_found": dept is not None,
                "default_assignee": cat.default_assignee if cat else None,
            }
        ]
        next_state: GrievanceGraphState = {
            **state,
            "category_found": cat is not None,
            "category_sensitive": bool(cat.sensitive) if cat else False,
            "category_identity_hiding": bool(cat.identity_hiding) if cat else False,
            "category_auto_resolution_allowed": bool(cat.auto_resolution_allowed) if cat else False,
            "category_default_assignee": cat.default_assignee if cat else None,
            "department_found": dept is not None,
            "human_review_required": hr_required,
            "human_review_reasons": reasons,
            "trace_events": traces,
            "completed_nodes": _mark_done(state, "category_master_lookup_node"),
        }
        _persist_checkpoint(
            db, run, next_state, current_node="category_master_lookup_node", status="RUNNING"
        )
        return next_state

    def rag_evidence_retrieval_node(state: GrievanceGraphState) -> GrievanceGraphState:
        if "rag_evidence_retrieval_node" in (state.get("completed_nodes") or []):
            return state
        grievance = tools.read_grievance(db, UUID(state["grievance_id"]))
        errors = list(state.get("errors") or [])
        try:
            rag_res = search_similar_historical_cases(
                db,
                query=grievance.complaint_text if grievance else "",
                category_id=grievance.category_id if grievance else None,
                top_k=5,
                provider=embedding_provider,
            )
            evidence_summary = {
                "source_grievance_ids": rag_res.source_grievance_ids,
                "retrieval_quality": rag_res.retrieval_quality,
                "authorizes_auto_closure": False,
            }
        except (EmbeddingProviderError, ValueError) as exc:
            errors.append(f"rag_evidence_retrieval_node: {exc}")
            evidence_summary = {
                "source_grievance_ids": [],
                "retrieval_quality": "NONE",
                "authorizes_auto_closure": False,
            }

        traces = list(state.get("trace_events") or []) + [
            {"node": "rag_evidence_retrieval_node", "timestamp": _now_iso()}
        ]
        next_state: GrievanceGraphState = {
            **state,
            "evidence_summary": evidence_summary,
            "errors": errors,
            "trace_events": traces,
            "completed_nodes": _mark_done(state, "rag_evidence_retrieval_node"),
        }
        _persist_checkpoint(
            db, run, next_state, current_node="rag_evidence_retrieval_node", status="RUNNING"
        )
        return next_state

    def duplicate_detection_node(state: GrievanceGraphState) -> GrievanceGraphState:
        if "duplicate_detection_node" in (state.get("completed_nodes") or []):
            return state
        grievance = tools.read_grievance(db, UUID(state["grievance_id"]))
        errors = list(state.get("errors") or [])
        reasons = list(state.get("human_review_reasons") or [])
        hr_required = bool(state.get("human_review_required"))
        try:
            dup_res = detect_and_group_duplicates(
                db,
                grievance_id=grievance.id,
                auto_group=False,
                provider=embedding_provider,
            )
            dup_summary = {
                "decision": dup_res.decision,
                "human_review_required": dup_res.human_review_required,
                "candidate_count": len(dup_res.candidates),
            }
            if dup_res.human_review_required:
                hr_required = True
                reasons.append("AMBIGUOUS_DUPLICATE_CANDIDATE")
        except (EmbeddingProviderError, ValueError) as exc:
            errors.append(f"duplicate_detection_node: {exc}")
            dup_summary = {"decision": "UNAVAILABLE", "candidate_count": 0}

        traces = list(state.get("trace_events") or []) + [
            {"node": "duplicate_detection_node", "timestamp": _now_iso()}
        ]
        next_state: GrievanceGraphState = {
            **state,
            "duplicate_result": dup_summary,
            "human_review_required": hr_required,
            "human_review_reasons": reasons,
            "errors": errors,
            "trace_events": traces,
            "completed_nodes": _mark_done(state, "duplicate_detection_node"),
        }
        _persist_checkpoint(
            db, run, next_state, current_node="duplicate_detection_node", status="RUNNING"
        )
        return next_state

    def policy_evaluation_node(state: GrievanceGraphState) -> GrievanceGraphState:
        if "policy_evaluation_node" in (state.get("completed_nodes") or []):
            return state
        grievance = tools.read_grievance(db, UUID(state["grievance_id"]))
        route_dec = evaluate_policy(
            db,
            proposed_action=PolicyAction.AUTO_ROUTE,
            category_id=grievance.category_id if grievance else None,
            classification_confidence=state.get("classification_confidence"),
            missing_mandatory_fields=state.get("missing_mandatory_fields"),
            grievance_id=grievance.id if grievance else None,
            related_entity_type="workflow_runs",
            related_entity_id=str(run.id),
        )
        resolve_dec = evaluate_policy(
            db,
            proposed_action=PolicyAction.AUTO_RESOLVE,
            category_id=grievance.category_id if grievance else None,
            classification_confidence=state.get("classification_confidence"),
            missing_mandatory_fields=state.get("missing_mandatory_fields"),
            grievance_id=grievance.id if grievance else None,
            related_entity_type="workflow_runs",
            related_entity_id=str(run.id),
        )
        reasons = list(state.get("human_review_reasons") or [])
        hr_required = bool(state.get("human_review_required"))
        if route_dec.human_review_required or resolve_dec.human_review_required:
            hr_required = True
            reasons.extend(route_dec.reason_codes)

        traces = list(state.get("trace_events") or []) + [
            {
                "node": "policy_evaluation_node",
                "timestamp": _now_iso(),
                "auto_route": route_dec.decision_status.value,
                "auto_resolve": resolve_dec.decision_status.value,
            }
        ]
        next_state: GrievanceGraphState = {
            **state,
            "policy_decisions": {
                "auto_route": route_dec.model_dump(mode="json"),
                "auto_resolve": resolve_dec.model_dump(mode="json"),
            },
            "human_review_required": hr_required,
            "human_review_reasons": reasons,
            "trace_events": traces,
            "completed_nodes": _mark_done(state, "policy_evaluation_node"),
        }
        _persist_checkpoint(db, run, next_state, current_node="policy_evaluation_node", status="RUNNING")
        return next_state

    def sla_assessment_node(state: GrievanceGraphState) -> GrievanceGraphState:
        if "sla_assessment_node" in (state.get("completed_nodes") or []):
            return state
        grievance = tools.read_grievance(db, UUID(state["grievance_id"]))
        sla_res = assess_grievance_sla(db, grievance)
        executed = list(state.get("executed_actions") or [])
        if sla_res.risk_level in {"MEDIUM", "HIGH", "CRITICAL"}:
            alert = tools.create_sla_alert_tool(db, sla_res)
            if alert is not None and "CREATE_SLA_ALERT" not in executed:
                executed.append("CREATE_SLA_ALERT")

        traces = list(state.get("trace_events") or []) + [
            {
                "node": "sla_assessment_node",
                "timestamp": _now_iso(),
                "risk_level": sla_res.risk_level,
                "sla_state": sla_res.sla_state,
            }
        ]
        next_state: GrievanceGraphState = {
            **state,
            "sla_assessment": sla_res.model_dump(mode="json"),
            "executed_actions": executed,
            "trace_events": traces,
            "completed_nodes": _mark_done(state, "sla_assessment_node"),
        }
        _persist_checkpoint(db, run, next_state, current_node="sla_assessment_node", status="RUNNING")
        return next_state

    def department_routing_node(state: GrievanceGraphState) -> GrievanceGraphState:
        if "department_routing_node" in (state.get("completed_nodes") or []):
            return state
        grievance = tools.read_grievance(db, UUID(state["grievance_id"]))
        cat, dept = tools.lookup_category_and_department(
            db, grievance.category_id, grievance.department_id
        )
        recommended_dept = (
            dept.department_id if dept else (cat.department_id if cat else grievance.department_id)
        )
        recommended_assignee = cat.default_assignee if cat else None
        reasons = list(state.get("human_review_reasons") or [])
        hr_required = bool(state.get("human_review_required"))
        if not recommended_dept or (dept is None and cat is None):
            hr_required = True
            reasons.append("UNKNOWN_DEPARTMENT_ROUTING")

        traces = list(state.get("trace_events") or []) + [
            {
                "node": "department_routing_node",
                "timestamp": _now_iso(),
                "recommended_department_id": recommended_dept,
                "recommended_assignee": recommended_assignee,
            }
        ]
        next_state: GrievanceGraphState = {
            **state,
            "recommended_department_id": recommended_dept,
            "recommended_assignee": recommended_assignee,
            "human_review_required": hr_required,
            "human_review_reasons": reasons,
            "trace_events": traces,
            "completed_nodes": _mark_done(state, "department_routing_node"),
        }
        _persist_checkpoint(
            db, run, next_state, current_node="department_routing_node", status="RUNNING"
        )
        return next_state

    def action_authorization_node(state: GrievanceGraphState) -> GrievanceGraphState:
        if "action_authorization_node" in (state.get("completed_nodes") or []):
            return state
        grievance = tools.read_grievance(db, UUID(state["grievance_id"]))
        route_status = (
            (state.get("policy_decisions") or {}).get("auto_route", {}).get("decision_status")
        )
        hr_required = bool(state.get("human_review_required"))
        authorized: list[str] = []
        if route_status == DecisionStatus.ALLOWED.value and not hr_required:
            authorized.extend(["ASSIGN_DEPARTMENT", "CREATE_SIMULATED_NOTIFICATION"])
        if hr_required or (grievance and (grievance.sensitive or grievance.identity_hiding)):
            hr_required = True
            authorized = ["REQUEST_HUMAN_REVIEW"]

        traces = list(state.get("trace_events") or []) + [
            {
                "node": "action_authorization_node",
                "timestamp": _now_iso(),
                "authorized_actions": authorized,
            }
        ]
        next_state: GrievanceGraphState = {
            **state,
            "authorized_actions": authorized,
            "human_review_required": hr_required,
            "trace_events": traces,
            "completed_nodes": _mark_done(state, "action_authorization_node"),
        }
        _persist_checkpoint(
            db, run, next_state, current_node="action_authorization_node", status="RUNNING"
        )
        return next_state

    def human_review_node(state: GrievanceGraphState) -> GrievanceGraphState:
        grievance = tools.read_grievance(db, UUID(state["grievance_id"]))
        reason = "; ".join(
            dict.fromkeys(state.get("human_review_reasons") or ["POLICY_HUMAN_REVIEW"])
        )
        review = tools.create_human_review_idempotent(
            db,
            grievance_id=grievance.id,
            review_reason=reason,
        )
        tools.update_permitted_status(
            db,
            grievance=grievance,
            new_status="UNDER_REVIEW",
            actor_type="WORKFLOW_ORCHESTRATOR",
            actor_id=str(run.id),
            reason="Paused pending authorized human review.",
        )
        traces = list(state.get("trace_events") or []) + [
            {
                "node": "human_review_node",
                "event": "PAUSED",
                "review_id": str(review.id),
                "timestamp": _now_iso(),
            }
        ]
        next_state: GrievanceGraphState = {
            **state,
            "human_review_id": str(review.id),
            "status": "WAITING_HUMAN_REVIEW",
            "trace_events": traces,
        }
        _persist_checkpoint(
            db,
            run,
            next_state,
            current_node="human_review_node",
            status="WAITING_HUMAN_REVIEW",
        )
        db.commit()
        db.refresh(run)
        return next_state

    def audit_and_response_node(state: GrievanceGraphState) -> GrievanceGraphState:
        if "audit_and_response_node" in (state.get("completed_nodes") or []):
            return state
        grievance = tools.read_grievance(db, UUID(state["grievance_id"]))
        reviewer_decision = state.get("reviewer_decision")
        should_assign = (
            "ASSIGN_DEPARTMENT" in (state.get("authorized_actions") or [])
            or reviewer_decision in {"APPROVE", "MODIFY"}
        )
        dept_id = state.get("recommended_department_id") or grievance.department_id
        executed = list(state.get("executed_actions") or [])
        exec_ids = list(state.get("action_execution_ids") or [])

        if should_assign and dept_id:
            assign_rec, _ = execute_action(
                db,
                grievance_id=grievance.id,
                action_type="ASSIGN_DEPARTMENT",
                idempotency_key=f"wf:{run.id}:assign_dept:{dept_id}",
                payload={
                    "department_id": dept_id,
                    "reason": (
                        f"Authorized routing (default_assignee={state.get('recommended_assignee') or 'duty_officer'})."
                    ),
                },
                actor_type="HUMAN_OFFICER" if reviewer_decision else "AI_SYSTEM",
                actor_id=str(run.id),
                workflow_run_id=run.id,
                classification_confidence=state.get("classification_confidence"),
                human_approved=bool(reviewer_decision in {"APPROVE", "MODIFY"}),
            )
            exec_ids.append(str(assign_rec.id))
            if assign_rec.execution_status == "SUCCEEDED" and "ASSIGN_DEPARTMENT" not in executed:
                executed.append("ASSIGN_DEPARTMENT")

            notif_rec, _ = execute_action(
                db,
                grievance_id=grievance.id,
                action_type="CREATE_NOTIFICATION",
                idempotency_key=f"wf:{run.id}:notify_dept:{dept_id}",
                payload={
                    "department_id": dept_id,
                    "channel": "MOCK_EMAIL",
                    "recipient_type": "DEPARTMENT_DEMO",
                    "template_key": "ROUTED",
                    "subject": f"New grievance routed: {grievance.reference_number}",
                },
                actor_type="AI_SYSTEM",
                actor_id=str(run.id),
                workflow_run_id=run.id,
                classification_confidence=state.get("classification_confidence"),
                human_approved=bool(reviewer_decision in {"APPROVE", "MODIFY"}),
            )
            exec_ids.append(str(notif_rec.id))
            if (
                notif_rec.execution_status == "SUCCEEDED"
                and "CREATE_SIMULATED_NOTIFICATION" not in executed
            ):
                executed.append("CREATE_SIMULATED_NOTIFICATION")

        tools.record_audit_event(
            db,
            grievance_id=grievance.id,
            actor_type="AI_SYSTEM",
            actor_id=str(run.id),
            action="WORKFLOW_COMPLETED",
            policy_reason="LangGraph 11-node workflow completed with policy enforcement intact.",
            confidence=state.get("classification_confidence"),
            related_entity_type="workflow_runs",
            related_entity_id=str(run.id),
            details={
                "executed_actions": executed,
                "action_execution_ids": exec_ids,
                "reviewer_decision": reviewer_decision,
                "recommended_assignee": state.get("recommended_assignee"),
                "error_count": len(state.get("errors") or []),
            },
        )
        traces = list(state.get("trace_events") or []) + [
            {
                "node": "audit_and_response_node",
                "timestamp": _now_iso(),
                "executed_actions": executed,
            }
        ]
        next_state: GrievanceGraphState = {
            **state,
            "status": "COMPLETED",
            "executed_actions": executed,
            "action_execution_ids": exec_ids,
            "trace_events": traces,
            "completed_nodes": _mark_done(state, "audit_and_response_node"),
        }
        _persist_checkpoint(
            db,
            run,
            next_state,
            current_node="audit_and_response_node",
            status="COMPLETED",
        )
        db.commit()
        db.refresh(run)
        return next_state

    def route_after_authorization(state: GrievanceGraphState) -> str:
        completed = state.get("completed_nodes") or []
        if state.get("human_review_required") and "human_review_node" not in completed:
            return "human_review_node"
        return "audit_and_response_node"

    graph = StateGraph(GrievanceGraphState)
    graph.add_node("intake_validation_node", intake_validation_node)
    graph.add_node("classification_node", classification_node)
    graph.add_node("category_master_lookup_node", category_master_lookup_node)
    graph.add_node("rag_evidence_retrieval_node", rag_evidence_retrieval_node)
    graph.add_node("duplicate_detection_node", duplicate_detection_node)
    graph.add_node("policy_evaluation_node", policy_evaluation_node)
    graph.add_node("sla_assessment_node", sla_assessment_node)
    graph.add_node("department_routing_node", department_routing_node)
    graph.add_node("action_authorization_node", action_authorization_node)
    graph.add_node("human_review_node", human_review_node)
    graph.add_node("audit_and_response_node", audit_and_response_node)

    graph.add_edge(START, "intake_validation_node")
    graph.add_edge("intake_validation_node", "classification_node")
    graph.add_edge("classification_node", "category_master_lookup_node")
    graph.add_edge("category_master_lookup_node", "rag_evidence_retrieval_node")
    graph.add_edge("rag_evidence_retrieval_node", "duplicate_detection_node")
    graph.add_edge("duplicate_detection_node", "policy_evaluation_node")
    graph.add_edge("policy_evaluation_node", "sla_assessment_node")
    graph.add_edge("sla_assessment_node", "department_routing_node")
    graph.add_edge("department_routing_node", "action_authorization_node")
    graph.add_conditional_edges(
        "action_authorization_node",
        route_after_authorization,
        {
            "human_review_node": "human_review_node",
            "audit_and_response_node": "audit_and_response_node",
        },
    )
    graph.add_edge("human_review_node", END)
    graph.add_edge("audit_and_response_node", END)

    return graph.compile()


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
    trace = start_trace(
        run_id=str(run.id),
        name="grievai.langgraph.workflow",
        metadata={
            "grievance_id": str(grievance.id),
            "category_id": grievance.category_id,
            "sensitive": grievance.sensitive,
        },
    )
    compiled = _build_graph(db, run, embedding_provider=embedding_provider)
    result_state = compiled.invoke(state)
    for event in result_state.get("trace_events") or []:
        add_span(
            trace,
            stage_name=str(event.get("node") or "unknown_node"),
            status="OK",
            metadata={k: v for k, v in event.items() if k != "node"},
        )
    db.refresh(run)
    finish_trace(trace, status=run.status)
    return run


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

    state: GrievanceGraphState = dict(run.state_json or {})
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

    state["trace_events"] = list(state.get("trace_events") or []) + [
        {
            "node": "human_review_node",
            "event": "RESUMED",
            "decision": norm_decision,
            "timestamp": _now_iso(),
        }
    ]

    tools.record_audit_event(
        db,
        grievance_id=run.grievance_id,
        actor_type="HUMAN_OFFICER",
        actor_id=reviewer_id,
        action=f"WORKFLOW_HUMAN_REVIEW_{norm_decision}",
        policy_reason="Human reviewer resumed paused LangGraph workflow.",
        related_entity_type="workflow_runs",
        related_entity_id=str(run.id),
        details={"decision": norm_decision, "override_department_id": override_department_id},
    )

    completed = list(run.completed_nodes or [])
    if "human_review_node" not in completed:
        completed.append("human_review_node")
    state["completed_nodes"] = completed
    run.completed_nodes = completed
    run.status = "RUNNING"
    db.flush()

    compiled = _build_graph(db, run, embedding_provider=embedding_provider)
    compiled.invoke(state)
    db.refresh(run)
    return run
