# GrievAI — Agentic Civic Grievance Redressal Platform

**GrievAI** is a policy-gated, multilingual (Marathi, Hindi, English) civic grievance redressal system built with **FastAPI**, **PostgreSQL (+ pgvector)**, and **Next.js**.

## Core Capabilities

- **Multilingual AI Intake (Text & Voice):** Accepts Marathi, Hindi, English, and mixed-language complaints with PII redaction, optional Sarvam AI / Whisper transcription, and explicit citizen confirmation before submission.
- **Deterministic Policy Engine:** Non-overridable Python safety rules fetched from PostgreSQL `grievance_categories`. Sensitive and identity-hiding grievances can **never** be automatically closed or resolved.
- **RAG Evidence Memory:** Resumable, idempotent embedding indexer (`grievance_embeddings`) retrieving historical cases with explicit `[GRV-XXXXX]` citations. Never fabricates missing resolutions or authorizes auto-closure.
- **Duplicate Detection & Incident Grouping:** Multi-signal scoring (`semantic + location + category + time`) associating related complaints via `incident_members` without deleting or merging individual grievances.
- **Predictive SLA Intelligence:** Transparent rule-based risk model (`sla-rules-v1.0`) with proactive, deduplicated `SLAAlert` generation.
- **Checkpointed Workflow Orchestration:** 9-node acyclic pipeline with pause/resume at `human_review_node`.
- **Controlled Action Execution & Simulated Notifications:** Idempotent action executor with simulated `MOCK_EMAIL`, `MOCK_SMS`, and `MOCK_WHATSAPP` records (zero real external messages).
- **Observability & Judge Demo Centre:** Optional Langfuse export with centralized PII/secret redaction and 5 deterministic synthetic `DEMO-` scenarios.

## Quick Start (Local Windows / PowerShell)

```powershell
# Backend
cd backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\uvicorn.exe app.main:app --reload

# Frontend (second terminal)
cd frontend
Copy-Item .env.local.example .env.local
npm install
npm run dev
```

Open:
- Citizen Portal: `http://localhost:3000/citizen`
- Officer Dashboard: `http://localhost:3000/officer`
- Judge Demo Centre: `http://localhost:3000/demo`
- API Docs: `http://localhost:8000/docs`

## Quick Start (Docker Compose with pgvector)

```bash
docker compose up --build
```

## Documentation

- [docs/architecture.md](docs/architecture.md)
- [docs/database-schema.md](docs/database-schema.md)
- [docs/api-contracts.md](docs/api-contracts.md)
- [docs/DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md)
- [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md)
- [docs/SECURITY_NOTES.md](docs/SECURITY_NOTES.md)
- [docs/OBSERVABILITY_SETUP.md](docs/OBSERVABILITY_SETUP.md)
- [docs/JUDGE_DEMO_GUIDE.md](docs/JUDGE_DEMO_GUIDE.md)
- [docs/TRACE_PRIVACY.md](docs/TRACE_PRIVACY.md)
- [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md)
