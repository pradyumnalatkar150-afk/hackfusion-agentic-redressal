# GrievAI — Testing Report

All backend unit and integration suites use isolated in-memory SQLite databases so development/production PostgreSQL data is never mutated during tests.

## Test Suites

| Suite | File | Scope |
| :--- | :--- | :--- |
| CSV Import | `backend/tests/test_import_pipeline.py` | Fresh import, idempotency, counts rollback, duplicate IDs, sensitive auto-close guard |
| Core APIs | `backend/tests/test_core_apis.py` | `/api/v1` routes, health, reference, pagination/filters, metrics, `503` DB errors |
| Grievance Workflow | `backend/tests/test_grievance_workflow.py` | Draft CRUD, idempotent confirmation, category-master flags, rollback |
| Policy Engine | `backend/tests/test_policy_engine.py` | Sensitive & identity-hiding denials, threshold boundaries, RAG non-authority, fail-safe |
| Multilingual Intake | `backend/tests/test_intake_service.py` | MR/HI/EN/mixed, PII redaction, LLM flag override prevention, malformed JSON |
| Voice-to-Text | `backend/tests/test_voice_intake.py` | Consent, empty/invalid/disguised audio, `confidence=None`, provider failure |
| RAG Memory | `backend/tests/test_rag_service.py` | Idempotent indexing, cross-language retrieval, missing resolution honesty, dimension mismatch |
| Duplicate Grouping | `backend/tests/test_duplicate_grouping.py` | Same-locality grouping, idempotency, intact records, contradictory talukas, ambiguous review |
| SLA Intelligence | `backend/tests/test_sla_service.py` | Active/approaching/breached/resolved/unknown SLA, deduplicated alerts, acknowledgement |
| Workflow Orchestration | `backend/tests/test_workflow_orchestration.py` | Normal run, sensitive pause/resume, low-confidence pause, audit trail |
| Action Executor | `backend/tests/test_action_executor.py` | Idempotent execution, invalid dept, sensitive close denial, bad transition, simulated notices |
| Observability & Demo | `backend/tests/test_observability_and_demo.py` | PII/secret redaction, spans, provider fallback, 5 demo scenarios, isolated reset |
| Unseen Evaluation | `backend/tests/test_unseen_evaluation.py` | Unseen safety, conflicting locations, LLM timeout, observability outage |

## Last Verified Runs (from user terminal screenshots)

- Pre-observability suite: **36/36 passed** (`1.172s`)
- Post-observability suite: **53/54 passed** (`3.242s`) — fixed Scenario A locality collision (`Ardhapur / Ardhapur Town`) in `backend/app/services/demo_service.py`.
- Re-run locally to verify the updated **60 tests** (54 + 6 unseen evaluation tests):

```powershell
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
