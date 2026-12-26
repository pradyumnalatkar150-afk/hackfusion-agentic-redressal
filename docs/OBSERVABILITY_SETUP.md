# GrievAI — Observability Setup Guide

GrievAI uses **Langfuse** (optional external export) paired with a built-in **sanitized local trace viewer**.

## Environment Variables (`backend/.env`)

```env
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com
```

## Optional SDK Installation

```powershell
cd backend
.\.venv\Scripts\pip.exe install "langfuse>=2.0.0"
```

## Failure Resilience

If `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` are unset, the SDK is not installed, or the Langfuse host is unreachable:
- Grievance workflows continue operating normally without raising errors.
- Sanitized traces are still recorded locally and viewable via `GET /api/v1/observability/traces` and the `/demo` Demo Centre.
- Check live status via `GET /api/v1/observability/status`.

## Generating a Public Judging Trace

1. Configure Langfuse keys and run a synthetic scenario from `/demo`.
2. Open the specific trace in your Langfuse project (verify no PII or secrets are present).
3. Use Langfuse's **Share Trace** toggle on that single synthetic trace only — never share the entire project or account.
