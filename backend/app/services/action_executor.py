"""Controlled Autonomous Action Executor.

Centralizes all backend mutations requested by workflows or officers:
  1. ASSIGN_DEPARTMENT
  2. UPDATE_STATUS
  3. CREATE_HUMAN_REVIEW
  4. CREATE_SLA_ALERT
  5. CREATE_NOTIFICATION (simulated only)
  6. ASSOCIATE_INCIDENT (never merges/deletes grievances)
  7. ESCALATE_GRIEVANCE

Security & reliability guarantees:
- Every action is checked by the deterministic policy engine.
- Sensitive and identity-hiding grievances can NEVER be automatically resolved/closed.
- Idempotency key prevents duplicate execution on retries or workflow recovery.
- Every execution (success, failure, denial) is recorded in `action_executions` and `operational_audit_logs`.
- Never sends real emails, SMS, WhatsApp messages, or webhooks.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import tools
from app.models.action import ActionExecution
from app.models.operational import (
    GrievanceStatusHistory,
    IncidentMember,
    OperationalGrievance,
    OperationalIncident,
)
from app.models.reference import Department
from app.services.notification_service import create_simulated_notification_record
from app.services.policy_engine import DecisionStatus, PolicyAction, evaluate_policy
from app.services.sla_service import assess_grievance_sla, create_alert_if_needed

ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "SUBMITTED": {"UNDER_REVIEW", "IN_PROGRESS", "AWAITING_CLARIFICATION", "ESCALATED"},
    "AWAITING_CLARIFICATION": {"UNDER_REVIEW", "IN_PROGRESS"},
    "UNDER_REVIEW": {"IN_PROGRESS", "ESCALATED", "RESOLVED", "CLOSED"},
    "IN_PROGRESS": {"UNDER_REVIEW", "ESCALATED", "RESOLVED", "CLOSED"},
    "ESCALATED": {"UNDER_REVIEW", "IN_PROGRESS", "RESOLVED", "CLOSED"},
    "RESOLVED": {"CLOSED"},
    "CLOSED": set(),
}

CLOSING_STATUSES = {"RESOLVED", "CLOSED"}


def _policy_action_for(action_type: str, payload: dict) -> PolicyAction:
    if action_type == "ASSIGN_DEPARTMENT":
        return PolicyAction.AUTO_ROUTE
    if action_type == "UPDATE_STATUS":
        target = str(payload.get("new_status") or "").strip().upper()
        if target in CLOSING_STATUSES:
            return PolicyAction.AUTO_RESOLVE
        return PolicyAction.AUTO_ROUTE
    if action_type == "CREATE_HUMAN_REVIEW":
        return PolicyAction.HUMAN_REVIEW
    return PolicyAction.AUTO_ROUTE


def execute_action(
    db: Session,
    *,
    grievance_id: UUID,
    action_type: str,
    idempotency_key: str,
    payload: dict | None = None,
    actor_type: str = "WORKFLOW_ORCHESTRATOR",
    actor_id: str | None = None,
    workflow_run_id: UUID | None = None,
    classification_confidence: float | None = 0.85,
    human_approved: bool = False,
) -> tuple[ActionExecution, bool]:
    """Execute a policy-checked, idempotent backend action. Returns (record, idempotent_replay)."""
    clean_key = idempotency_key.strip()
    existing = db.scalar(
        select(ActionExecution).where(ActionExecution.idempotency_key == clean_key)
    )
    if existing is not None:
        return existing, True

    grievance = db.get(OperationalGrievance, grievance_id)
    if grievance is None:
        raise LookupError("Operational grievance not found.")

    action_payload = dict(payload or {})
    policy_action = _policy_action_for(action_type, action_payload)

    policy_decision = evaluate_policy(
        db,
        proposed_action=policy_action,
        category_id=grievance.category_id,
        classification_confidence=classification_confidence,
        grievance_id=grievance.id,
        related_entity_type="action_executions",
        related_entity_id=clean_key,
        actor_type="POLICY_ENGINE",
        actor_id="action-executor-gate-v1",
    )

    # Strict hard gate: sensitive / identity-hiding grievances can NEVER auto-close
    target_status = (
        str(action_payload.get("new_status") or "").strip().upper()
        if action_type == "UPDATE_STATUS"
        else ""
    )
    is_sensitive_close = (
        action_type == "UPDATE_STATUS"
        and target_status in CLOSING_STATUSES
        and (grievance.sensitive or grievance.identity_hiding)
    )

    denied_reason: str | None = None
    auth_result = "AUTHORIZED"
    if is_sensitive_close and not human_approved:
        denied_reason = "Sensitive or identity-hiding grievances can never be auto-closed."
        auth_result = "DENIED"
    elif (
        action_type != "CREATE_HUMAN_REVIEW"
        and policy_decision.decision_status == DecisionStatus.DENIED
        and not (human_approved and not is_sensitive_close)
    ):
        denied_reason = "; ".join(policy_decision.reason_codes) or "Denied by policy engine."
        auth_result = "PENDING_HUMAN_APPROVAL" if policy_decision.human_review_required else "DENIED"

    if denied_reason is not None:
        record = ActionExecution(
            idempotency_key=clean_key,
            grievance_id=grievance.id,
            workflow_run_id=workflow_run_id,
            action_type=action_type,
            actor_type=actor_type,
            actor_id=actor_id,
            payload=action_payload,
            policy_decision=policy_decision.decision_status.value,
            authorization_result=auth_result,
            execution_status=(
                "REQUIRES_HUMAN_REVIEW"
                if auth_result == "PENDING_HUMAN_APPROVAL"
                else "DENIED"
            ),
            result_details=None,
            error_details=denied_reason,
        )
        db.add(record)
        db.flush()
        tools.record_audit_event(
            db,
            grievance_id=grievance.id,
            actor_type=actor_type,
            actor_id=actor_id,
            action=f"ACTION_{action_type}_{record.execution_status}",
            policy_reason=denied_reason,
            confidence=classification_confidence,
            related_entity_type="action_executions",
            related_entity_id=str(record.id),
            details={"workflow_run_id": str(workflow_run_id) if workflow_run_id else None},
        )
        db.commit()
        db.refresh(record)
        return record, False

    # Authorized execution inside a single savepoint/transaction
    try:
        details = _dispatch_action(
            db,
            grievance=grievance,
            action_type=action_type,
            payload=action_payload,
            actor_type=actor_type,
            actor_id=actor_id,
            human_approved=human_approved,
        )
        exec_status = "SUCCEEDED"
        err_msg = None
    except Exception as exc:
        db.rollback()
        record = ActionExecution(
            idempotency_key=clean_key,
            grievance_id=grievance.id,
            workflow_run_id=workflow_run_id,
            action_type=action_type,
            actor_type=actor_type,
            actor_id=actor_id,
            payload=action_payload,
            policy_decision=policy_decision.decision_status.value,
            authorization_result=auth_result,
            execution_status="FAILED",
            result_details=None,
            error_details=str(exc),
        )
        db.add(record)
        db.flush()
        tools.record_audit_event(
            db,
            grievance_id=grievance.id,
            actor_type=actor_type,
            actor_id=actor_id,
            action=f"ACTION_{action_type}_FAILED",
            policy_reason=str(exc),
            related_entity_type="action_executions",
            related_entity_id=str(record.id),
            details={"workflow_run_id": str(workflow_run_id) if workflow_run_id else None},
        )
        db.commit()
        db.refresh(record)
        return record, False

    record = ActionExecution(
        idempotency_key=clean_key,
        grievance_id=grievance.id,
        workflow_run_id=workflow_run_id,
        action_type=action_type,
        actor_type=actor_type,
        actor_id=actor_id,
        payload=action_payload,
        policy_decision=policy_decision.decision_status.value,
        authorization_result=auth_result,
        execution_status=exec_status,
        result_details=details,
        error_details=err_msg,
    )
    db.add(record)
    db.flush()
    tools.record_audit_event(
        db,
        grievance_id=grievance.id,
        actor_type=actor_type,
        actor_id=actor_id,
        action=f"ACTION_{action_type}_SUCCEEDED",
        policy_reason="Policy authorized and action executed safely.",
        confidence=classification_confidence,
        related_entity_type="action_executions",
        related_entity_id=str(record.id),
        details={
            "workflow_run_id": str(workflow_run_id) if workflow_run_id else None,
            "result": details,
        },
    )
    db.commit()
    db.refresh(record)
    return record, False


def _dispatch_action(
    db: Session,
    *,
    grievance: OperationalGrievance,
    action_type: str,
    payload: dict,
    actor_type: str,
    actor_id: str | None,
    human_approved: bool,
) -> dict:
    if action_type == "ASSIGN_DEPARTMENT":
        dept_id = str(payload.get("department_id") or "").strip()
        if not dept_id or db.get(Department, dept_id) is None:
            raise ValueError(f"Invalid department_id: {dept_id!r}.")
        assignment = tools.create_department_assignment_idempotent(
            db,
            grievance_id=grievance.id,
            department_id=dept_id,
            assigned_by=actor_id or actor_type,
            reason=str(payload.get("reason") or "Authorized department assignment."),
        )
        return {
            "department_id": dept_id,
            "created": assignment is not None,
        }

    if action_type == "UPDATE_STATUS":
        new_status = str(payload.get("new_status") or "").strip().upper()
        current = grievance.status.strip().upper()
        allowed = ALLOWED_STATUS_TRANSITIONS.get(current, set())
        if new_status not in allowed:
            raise ValueError(f"Invalid status transition: {current} -> {new_status}.")
        if new_status in CLOSING_STATUSES and (grievance.sensitive or grievance.identity_hiding) and not human_approved:
            raise PermissionError("Sensitive grievance requires human approval to close.")
        grievance.status = new_status
        db.add(
            GrievanceStatusHistory(
                grievance_id=grievance.id,
                from_status=current,
                to_status=new_status,
                changed_by_actor_type=actor_type,
                changed_by_actor_id=actor_id,
                reason=str(payload.get("reason") or "Controlled status update."),
            )
        )
        db.flush()
        return {"from_status": current, "to_status": new_status}

    if action_type == "CREATE_HUMAN_REVIEW":
        review = tools.create_human_review_idempotent(
            db,
            grievance_id=grievance.id,
            review_reason=str(payload.get("review_reason") or "Requested by action executor."),
            reviewer_role=str(payload.get("reviewer_role") or "DISTRICT_OFFICER"),
        )
        return {"review_id": str(review.id), "decision": review.decision}

    if action_type == "CREATE_SLA_ALERT":
        assessment = assess_grievance_sla(db, grievance)
        alert = create_alert_if_needed(db, assessment)
        return {
            "alert_created": alert is not None,
            "alert_id": str(alert.id) if alert else None,
            "risk_level": assessment.risk_level,
        }

    if action_type == "CREATE_NOTIFICATION":
        notif = create_simulated_notification_record(
            db,
            grievance_id=grievance.id,
            department_id=payload.get("department_id") or grievance.department_id,
            channel=str(payload.get("channel") or "MOCK_EMAIL"),
            recipient_type=str(payload.get("recipient_type") or "DEPARTMENT_DEMO"),
            template_key=str(payload.get("template_key") or "ROUTED"),
            context={
                "reference_number": grievance.reference_number,
                "department_id": grievance.department_id,
                "status": grievance.status,
                "risk_level": str(payload.get("risk_level") or "MEDIUM"),
            },
            subject=payload.get("subject"),
            status="simulated",
        )
        return {
            "notification_id": str(notif.id),
            "channel": notif.channel,
            "status": notif.status,
            "is_simulated": True,
        }

    if action_type == "ASSOCIATE_INCIDENT":
        incident_id_raw = payload.get("incident_id")
        if not incident_id_raw:
            raise ValueError("Missing incident_id for ASSOCIATE_INCIDENT.")
        incident_id = UUID(str(incident_id_raw))
        incident = db.get(OperationalIncident, incident_id)
        if incident is None:
            raise ValueError("Incident not found.")
        existing = db.scalar(
            select(IncidentMember).where(
                IncidentMember.incident_id == incident_id,
                IncidentMember.grievance_id == grievance.id,
            )
        )
        if existing is None:
            db.add(
                IncidentMember(
                    incident_id=incident_id,
                    grievance_id=grievance.id,
                    grievance_reference_number=grievance.reference_number,
                    linked_reason=str(payload.get("reason") or "Controlled incident association."),
                )
            )
            db.flush()
            created = True
        else:
            created = False
        return {"incident_id": str(incident_id), "associated": True, "created": created}

    if action_type == "ESCALATE_GRIEVANCE":
        current = grievance.status.strip().upper()
        if current not in CLOSING_STATUSES and current != "ESCALATED":
            grievance.status = "ESCALATED"
            db.add(
                GrievanceStatusHistory(
                    grievance_id=grievance.id,
                    from_status=current,
                    to_status="ESCALATED",
                    changed_by_actor_type=actor_type,
                    changed_by_actor_id=actor_id,
                    reason=str(payload.get("reason") or "Escalated for supervisor review."),
                )
            )
        notif = create_simulated_notification_record(
            db,
            grievance_id=grievance.id,
            department_id=grievance.department_id,
            channel="MOCK_EMAIL",
            recipient_type="SUPERVISOR_DEMO",
            template_key="ESCALATED",
            context={
                "reference_number": grievance.reference_number,
                "department_id": grievance.department_id,
                "status": "ESCALATED",
            },
            subject=f"Escalation: {grievance.reference_number}",
            status="simulated",
        )
        return {"escalated": True, "notification_id": str(notif.id), "is_simulated": True}

    raise ValueError(f"Unsupported action_type: {action_type!r}.")
