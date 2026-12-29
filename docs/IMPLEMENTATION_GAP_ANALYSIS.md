# GrievAI — Implementation Gap Analysis (HackFusion 4.0)

**Project:** HackFusion Agentic Redressal — **GrievAI**  
**Date:** 2026-12-28  
**Scope:** Audit of existing repository against official HackFusion 4.0 problem statement, Participant Dataset Usage Guide, and Final Technical Blueprint v2.0.

---

## 1. Source-Asset Audit (CRITICAL BLOCKER)

| Official Asset | Expected Schema / Size | Repository Status | Notes |
| --- | --- | --- | --- |
| `data/department_directory.csv` | 20 rows (`D001`–`D020`), 8 official cols (+ optional `is_real_contact`, `notes`) | **PRESENT (20/20)** | Headers and IDs match official guide; includes `is_real_contact` and `notes`. |
| `data/mock_grievance_history.csv` | 800 rows (`GRV-00001`–`GRV-00800`), 19 official cols (+ optional `data_origin`) | **PRESENT (800/800)** | Headers and IDs match official guide; references categories `C001`–`C030` and departments `D001`–`D020`. |
| `data/grievance_category_master.csv` | **30 rows (`C001`–`C030`)**, official cols including `responsible_department_id`, `default_assignee`, `sla_days`, `sensitive`, `identity_hiding`, `default_priority`, `auto_resolution_allowed`, `policy_note` | **RESTORED (30/30)** | Official 30-row file supplied by user and written to `data/grievance_category_master.csv`. `policy_note` is mapped into `GrievanceCategory.notes`. |
| `data/README_dataset_notes.txt` | Original dataset notes and schema documentation | **MISSING** | Not present in `data/`. |

> **Environment Note:** Workspace-wide shell search (`run_command`) is currently blocked with `Access is denied.` in this environment. Only files reachable via direct read tools (`data/`, `backend/`, `frontend/`, `docs/`) were audited. A full local recursive search command is provided in the Part 1 report.

---

## 2. Existing Working Modules (Preserve)

- **Backend Core:** `backend/app/main.py`, `backend/app/core/config.py` (absolute `.env` path resolution, CORS allowlist), `backend/app/database/connection.py`.
- **Database Models (`backend/app/models/`):**
  - Reference & historical: `reference.py`, `grievance.py`, `incident.py`, `assignment.py`, `audit.py`, `sla.py`, `notification.py`, `review.py`.
  - Operational (10 UUID tables): `operational.py` (`grievance_drafts`, `operational_grievances`, `grievance_status_history`, `operational_grievance_assignments`, `operational_incidents`, `incident_members`, `operational_audit_logs`, `operational_human_reviews`, `notifications`, `sla_alerts`).
  - Vector/workflow/actions: `embedding.py`, `workflow.py`, `action.py`.
- **Alembic Migrations (`backend/migrations/`):** `20261225_0002` (operational schema), `20261225_0003` (embeddings with PG18 JSON fallback), `20261225_0004` (`workflow_runs`), `20261225_0005` (`action_executions`).
- **Services (`backend/app/services/`):** `policy_engine.py`, `pii_redaction.py`, `intake_service.py`, `stt_providers.py` (Sarvam AI primary, Whisper fallback), `embedding_providers.py`, `rag_service.py`, `duplicate_service.py`, `sla_service.py`, `notification_service.py`, `action_executor.py`, `observability.py` (Langfuse + redacted local fallback), `demo_service.py`.
- **API v1 Routers (`backend/app/api/v1/`):** `health`, `reference`, `history`, `metrics`, `intake`, `voice`, `rag`, `incidents`, `sla`, `workflows`, `actions`, `officer`, `demo`, `drafts`, `grievances`.
- **Frontend (`frontend/src/`):** Next.js 15 + TypeScript + Tailwind + Recharts with pages `/`, `/citizen`, `/citizen/submit`, `/citizen/track`, `/officer`, `/officer/grievances/[id]`, `/officer/reviews`, `/officer/sla`, `/officer/audit`, `/demo`.

---

## 3. Confirmed Defects & Missing Requirements by Part

### Part 1 — Data Foundation & Database Integrity (ACTIVE)
1. **Placeholder Category Master:** `data/grievance_category_master.csv` has 3 scaffold rows instead of the official 30 rows (`C001`–`C030`). Blocks FK validation against the 800 historical rows.
2. **Missing `README_dataset_notes.txt`:** Cannot cross-check original notes TXT.
3. **Missing `default_assignee` on `GrievanceCategory`:** Model and API schema lack `default_assignee`.
4. **Column Alias Gap (`responsible_department_id`, `auto_resolution_allowed`):** Importer only reads `department_id` and `ai_auto_close_allowed`; does not map official headers `responsible_department_id` and `auto_resolution_allowed`.
5. **Unsafe Silent Boolean Defaulting:** `import_categories.py` and `import_history.py` call `parse_bool()` which converts missing/empty strings to `False`. Official safety flags (`sensitive`, `identity_hiding`, `auto_resolution_allowed`/`ai_auto_close_allowed`, `ai_auto_closed`) must **never** silently default to `False`.
6. **Non-official Fields Marked Required:** `import_departments.py` requires `is_real_contact`; `import_history.py` requires `data_origin`. Model `Grievance.data_origin` is `nullable=False`. These should be optional.
7. **Missing Embedding Metadata:** `grievance_embeddings` lacks `model_version` and `generated_at` columns.
8. **Missing Dry-Run Mode:** `validate_datasets.py` lacks `--dry-run` (rollback after full validation without committing).
9. **Outdated Database Documentation:** `docs/database-schema.md` is still a 10-line placeholder without ERD.
10. **Pending Live DB Migrations:** Previous screenshot showed `relation "workflow_runs" does not exist`, meaning migrations `20261225_0004` and `20261225_0005` were not yet applied in the local PostgreSQL database.

### Part 2 — Agent Intelligence & LangGraph Architecture (NOT STARTED)
1. `backend/app/agents/grievance_workflow.py` is currently a custom sequential Python runner, not a real LangGraph `StateGraph` with 11 nodes, conditional edges, and PostgreSQL checkpointing.
2. Classification confidence must be strictly backend-derived.
3. Routing must incorporate `default_assignee` from `GrievanceCategory`.
4. All state mutations must route exclusively through `action_executor.py`.

### Part 3 — Security, Governance, Reliability & Observability (NOT STARTED)
1. No real authentication / RBAC (citizen, officer, supervisor, admin) with password hashing and rate limiting.
2. Missing citizen dispute & auto-reopen loop.
3. Missing transactional outbox / separate worker process for async workflow execution.
4. Audit actor standardization (`AI_SYSTEM` / `HUMAN_OFFICER`) needs full alignment.
5. Langfuse public key needs configuration for live external traces (currently `local_fallback`).

### Part 4 — Competition-Grade Frontend Product (NOT STARTED)
1. Needs upgrade into the 7 product modules: Citizen Portal, Officer Command Center, Agent Intelligence Center, Grievance Investigation View, Supervisor Analytics, Governance & Audit Center, Judge Demo Centre.
2. Display `default_assignee`, genuine backend confidence, and resolution confirmation / dispute flow.
3. Ensure zero fake/hardcoded metrics.

---

## 4. Proposed Part 1 File Changes

| File | Change |
| --- | --- |
| `backend/app/models/reference.py` | Add `default_assignee` column to `GrievanceCategory`; add `responsible_department_id` and `auto_resolution_allowed` property aliases; make `Department.is_real_contact` nullable/optional-safe. |
| `backend/app/models/grievance.py` | Make `data_origin` nullable/optional (`nullable=True, default=None`). |
| `backend/app/models/embedding.py` | Add `model_version` and `generated_at` columns for RAG provenance metadata. |
| `backend/migrations/versions/20261228_0006_part1_data_foundation.py` | New Alembic migration (does not modify prior migrations) adding `default_assignee`, `model_version`, `generated_at`, and relaxing `data_origin` nullability. |
| `backend/app/schemas/reference.py` | Expose `default_assignee`, `responsible_department_id`, and `auto_resolution_allowed` alongside backward-compatible fields. |
| `backend/scripts/import_departments.py` | Make `is_real_contact` optional; enforce strict boolean parsing when present. |
| `backend/scripts/import_categories.py` | Support official headers (`responsible_department_id`, `default_assignee`, `auto_resolution_allowed`) and reject missing/empty safety flags instead of defaulting to `False`. |
| `backend/scripts/import_history.py` | Make `data_origin` optional; reject missing/empty official safety flags instead of defaulting to `False`. |
| `backend/scripts/validate_datasets.py` | Add `--dry-run` flag, validate `default_assignee`, detect placeholder category master, and write structured JSON report. |
| `backend/tests/test_import_pipeline.py` | Add tests for official header mapping, `default_assignee`, rejection of missing safety flags, optional `data_origin`/`is_real_contact`, and dry-run rollback. |
| `docs/database-schema.md` | Replace placeholder with complete schema documentation and Mermaid ERD. |
