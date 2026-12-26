# GrievAI — Security Notes

## Implemented Controls

- **Deterministic policy gating:** Sensitive and identity-hiding categories can never be auto-resolved or auto-closed by AI components or RAG scores.
- **Database constraints:** `ck_op_grievance_no_sensitive_auto_close`, `uq_incident_member`, unique `idempotency_key` on `action_executions`, and `ck_notifications_status`.
- **PII & secret redaction:** Phone numbers, emails, Aadhaar, PAN, API keys, and DSNs are redacted before external LLM calls (`pii_redaction.py`) and before trace export (`observability.py`).
- **Safe file uploads:** Voice upload requires explicit consent, enforces extension/MIME/size limits, and performs magic-byte header verification.
- **Simulated integrations only:** Zero real emails, SMS, WhatsApp messages, or webhooks are sent.
- **CORS:** Restricted to configured `CORS_ORIGINS` (defaults to localhost dev ports).
- **Citizen data projection:** Internal `reviewer_notes` are omitted from citizen-facing schemas.

## Known Gaps (Not Yet Implemented)

- **Authentication & RBAC:** JWT/session auth and server-side role enforcement separating citizens from officers are **not yet implemented**. Add real auth middleware before any public production deployment.
- **Rate limiting:** No API rate limiter is configured yet.
- **No formal compliance certification** is claimed.
