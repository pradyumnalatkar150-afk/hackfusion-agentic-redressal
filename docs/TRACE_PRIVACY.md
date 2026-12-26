# GrievAI — Trace Privacy & Redaction Policy

Every trace and span passes through `redact_trace_payload()` in `backend/app/services/observability.py` **before** any storage or external export.

## Fields Always Redacted

- Raw complaint descriptions (`complaint_text`, `original_text`, `raw_text`)
- Uploaded audio bytes (`audio`, `audio_bytes`)
- Personal identifiers (`citizen_name`, `name`, `phone`, `mobile`, `email`, `address`)
- Pattern-matched PII in free text (phone numbers, emails, Aadhaar, PAN)
- Private officer review notes (`reviewer_notes`)
- Credentials and tokens (`api_key`, `password`, `secret`, `token`, `authorization`, `database_url`, Gemini/OpenAI/Langfuse key prefixes, Postgres DSNs)

## Chain-of-Thought Policy

Private LLM chain-of-thought is **never** logged. Only concise decision explanations, policy reason codes, stage statuses, timestamps, and synthetic reference IDs are traced.

## Authoritative Audit Record

External traces are strictly for observability. PostgreSQL `operational_audit_logs` remains the authoritative internal audit record.
