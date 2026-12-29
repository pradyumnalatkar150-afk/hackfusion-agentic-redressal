# GrievAI — HackFusion 4.0 Implementation Roadmap

Four disciplined engineering parts with strict stop gates.

---

## PART 1 — Data Foundation & Database Integrity (Priority: CRITICAL)

**Goal:** Align models, migrations, importers, validation, RAG metadata, and docs with the official HackFusion 4.0 dataset specification.

- [x] Source-asset audit & restoration (20/20 departments ✅, 30/30 categories ✅, 800/800 grievances ✅; `README_dataset_notes.txt` optional/missing).
- [x] Add `default_assignee` and official field aliases (`responsible_department_id`, `auto_resolution_allowed`) to `GrievanceCategory` and API schemas.
- [x] Make non-official fields (`data_origin`, `is_real_contact`) optional.
- [x] Add `model_version` and `generated_at` to `grievance_embeddings`.
- [x] Create new Alembic migration `20261228_0006_part1_data_foundation.py`.
- [x] Upgrade importers to enforce strict boolean parsing (never silently default missing official safety flags to `False`) and map `policy_note` -> `notes`.
- [x] Add `--dry-run` mode and detailed reporting to `validate_datasets.py`.
- [x] Update `backend/tests/test_import_pipeline.py` and `docs/database-schema.md` with Mermaid ERD.
- [x] Run local migrations, tests, 30/20/800 import (`import_report.json`: `valid: true`, 0 errors, 0 warnings).

**Acceptance Gate:** 30/30 categories, 20/20 departments, 800/800 historical grievances, zero FK errors, idempotent rerun verified, tests passing, and explicit user approval before Part 2.

---

## PART 2 — Agent Intelligence & LangGraph Architecture (Priority: HIGH)

**Goal:** Upgrade the custom sequential workflow into a true LangGraph `StateGraph` with deterministic policy enforcement.

- [x] Real 11-node LangGraph `StateGraph` with conditional edges and durable PostgreSQL-compatible checkpointing (`workflow_runs`):
  1. `intake_validation_node`
  2. `classification_node`
  3. `category_master_lookup_node`
  4. `rag_evidence_retrieval_node`
  5. `duplicate_detection_node`
  6. `policy_evaluation_node`
  7. `sla_assessment_node`
  8. `department_routing_node` (using `default_assignee`)
  9. `action_authorization_node`
  10. `human_review_node` (pause/resume)
  11. `audit_and_response_node`
- [x] Missing/invalid classification confidence fails safe to human review.
- [x] Centralized policy-checked `action_executor.execute_action` for department assignment and simulated notifications with idempotency keys.
- [x] Run Part 2 tests locally and confirm pass before Part 3.

**Acceptance Gate:** End-to-end LangGraph unit/integration tests pass including pause/resume, sensitive case denial, and idempotency.

---

## PART 3 — Security, Governance, Reliability & Observability (Priority: HIGH)

**Goal:** Production-grade security, auditability, reliability, and live tracing.

- [x] Authentication & RBAC (`citizen`, `officer`, `supervisor`, `admin`) with salted PBKDF2-SHA256 hashing & HMAC-SHA256 bearer tokens (`app/core/security.py`, `app/api/v1/auth.py`).
- [x] Citizen resolution confirmation & dispute → auto-reopen loop (`citizen_disputes`, `/confirm-resolution`, `/dispute`, `/disputes`).
- [x] Transactional outbox model (`workflow_outbox`) + standalone worker (`scripts/run_outbox_worker.py`).
- [x] Alembic migration `20261228_0007_part3_governance_outbox.py`.
- [x] Live sanitized observability traces wired directly into the 11-node LangGraph workflow.
- [x] Run Part 3 migration & tests locally (`20261228_0007` applied; `test_part3_governance.py` 6/6 passed).

**Acceptance Gate:** RBAC boundary tests pass, dispute/reopen workflow works, outbox retries verified, zero PII leaked in traces.

---

## PART 4 — Competition-Grade Frontend Product (Priority: MEDIUM-HIGH)

**Goal:** Upgrade the Next.js frontend into cohesive product modules backed 100% by real APIs.

- [x] Citizen Portal: added resolution confirmation & dispute/auto-reopen UI + dispute history on `/citizen/track`.
- [x] Officer Investigation View (`/officer/grievances/[id]`): added `default_assignee`, `auto_resolution_allowed`, centralized `ActionExecution` panel, and live RAG Historical Evidence search.
- [x] Agent Intelligence Center (`/officer/agents`): 11-node LangGraph `StateGraph` overview, live observability status, and PII-redacted trace viewer.
- [x] Navbar & typed API client updated (removed hardcoded `classification_confidence: 0.9` in `runWorkflow`).
- [ ] Run `npm run build` locally to confirm clean production TypeScript/Next.js build.

**Acceptance Gate:** `npm run build` clean, zero hardcoded fake metrics, full citizen-to-officer demo flow verified.
