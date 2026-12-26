"""Simulated Notification Engine (MOCK_EMAIL, MOCK_SMS, MOCK_WHATSAPP).

Safety guarantees:
- NEVER sends real emails, SMS, WhatsApp messages, or HTTP webhooks.
- NEVER contacts placeholder addresses or phone numbers.
- Renders safe, escaped templates without unnecessary personal data.
"""

from __future__ import annotations

import html
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.operational import Notification

SUPPORTED_CHANNELS = {"MOCK_EMAIL", "MOCK_SMS", "MOCK_WHATSAPP"}
ALLOWED_STATUSES = {"pending", "simulated", "failed"}

_TEMPLATES = {
    "ROUTED": "Grievance {reference_number} has been routed to department {department_id}.",
    "ESCALATED": "Grievance {reference_number} has been escalated for supervisor review.",
    "STATUS_UPDATE": "Grievance {reference_number} status updated to {status}.",
    "SLA_ALERT": "Proactive SLA alert ({risk_level}) raised for grievance {reference_number}.",
}


def render_safe_template(template_key: str, context: dict[str, str]) -> str:
    template = _TEMPLATES.get(template_key.strip().upper())
    if template is None:
        template = "Update recorded for grievance {reference_number}."
    safe_ctx = {
        k: html.escape(str(v), quote=True)
        for k, v in context.items()
        if v is not None
    }
    safe_ctx.setdefault("reference_number", "UNKNOWN")
    safe_ctx.setdefault("department_id", "UNKNOWN")
    safe_ctx.setdefault("status", "UPDATED")
    safe_ctx.setdefault("risk_level", "MEDIUM")
    return template.format(**safe_ctx)


def create_simulated_notification_record(
    db: Session,
    *,
    grievance_id: UUID,
    department_id: str | None,
    channel: str = "MOCK_EMAIL",
    recipient_type: str = "DEPARTMENT_DEMO",
    template_key: str = "ROUTED",
    context: dict[str, str] | None = None,
    subject: str | None = None,
    status: str = "simulated",
) -> Notification:
    norm_channel = channel.strip().upper()
    if norm_channel not in SUPPORTED_CHANNELS:
        raise ValueError(
            f"Unsupported simulated channel {channel!r}. Allowed: {sorted(SUPPORTED_CHANNELS)}."
        )
    norm_status = status.strip().lower()
    if norm_status not in ALLOWED_STATUSES:
        raise ValueError(f"Unsupported notification status {status!r}.")

    body = render_safe_template(template_key, context or {})
    # Never store real emails/phones; record intended recipient type label only
    recipient_label = f"SIMULATED:{recipient_type.strip().upper()}"

    notif = Notification(
        grievance_id=grievance_id,
        department_id=department_id,
        channel=norm_channel,
        recipient_demo=recipient_label,
        subject=(html.escape(subject, quote=True)[:255] if subject else None),
        payload_preview=body,
        status=norm_status,
        is_simulated=True,
    )
    db.add(notif)
    db.flush()
    return notif
