# GrievAI — Database Schema & ERD (HackFusion 4.0)

Authoritative schema reference for the PostgreSQL database (`hackfusion_db`).

---

## 1. Official Dataset Joins

- `grievances.category_id` -> `grievance_categories.category_id`
- `grievances.department_id` -> `departments.department_id`
- `grievance_categories.department_id` (alias: `responsible_department_id`) -> `departments.department_id`

`grievance_categories` (Category Master) is the **authoritative source** for SLA, default assignee, sensitivity, identity-hiding, and auto-resolution eligibility (`ai_auto_close_allowed`, alias: `auto_resolution_allowed`).

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    DEPARTMENTS ||--o{ GRIEVANCE_CATEGORIES : "responsible_department_id"
    DEPARTMENTS ||--o{ GRIEVANCES : "department_id"
    GRIEVANCE_CATEGORIES ||--o{ GRIEVANCES : "category_id"
    GRIEVANCES ||--o{ INCIDENT_GRIEVANCES : "grievance_id"
    GRIEVANCES ||--o{ GRIEVANCE_ASSIGNMENTS : "grievance_id"
    GRIEVANCES ||--o{ SLA_TRACKING : "grievance_id"
    GRIEVANCES ||--o{ NOTIFICATION_LOGS : "grievance_id"
    GRIEVANCES ||--o{ HUMAN_REVIEWS : "grievance_id"
    GRIEVANCES ||--o{ AUDIT_LOGS : "grievance_id"

    OPERATIONAL_GRIEVANCES ||--o{ GRIEVANCE_STATUS_HISTORY : "grievance_id"
    OPERATIONAL_GRIEVANCES ||--o{ OPERATIONAL_GRIEVANCE_ASSIGNMENTS : "grievance_id"
    OPERATIONAL_GRIEVANCES ||--o{ INCIDENT_MEMBERS : "grievance_id"
    OPERATIONAL_INCIDENTS ||--o{ INCIDENT_MEMBERS : "incident_id"
    OPERATIONAL_GRIEVANCES ||--o{ SLA_ALERTS : "grievance_id"
    OPERATIONAL_GRIEVANCES ||--o{ WORKFLOW_RUNS : "grievance_id"
    OPERATIONAL_GRIEVANCES ||--o{ ACTION_EXECUTIONS : "grievance_id"
    WORKFLOW_RUNS ||--o{ ACTION_EXECUTIONS : "workflow_run_id"
    OPERATIONAL_GRIEVANCES ||--o{ OPERATIONAL_AUDIT_LOGS : "grievance_id"
    OPERATIONAL_GRIEVANCES ||--o{ OPERATIONAL_HUMAN_REVIEWS : "grievance_id"
    OPERATIONAL_GRIEVANCES ||--o{ NOTIFICATIONS : "grievance_id"
```

---

## 3. Core Tables

### Reference & Historical (Imported from Official CSVs)
| Table | PK | Purpose | Key Official Fields |
| --- | --- | --- | --- |
| `departments` | `department_id` (`VARCHAR(20)`) | 20 departments (`D001`–`D020`) | `department_name`, `service_scope`, `jurisdiction_type`, `jurisdiction_mapping`, `contact_email_demo`, `contact_channel`, `mock_webhook_id`, `is_real_contact` (optional) |
| `grievance_categories` | `category_id` (`VARCHAR(20)`) | 30 categories (`C001`–`C030`) | `category`, `subcategory`, `department_id` (`responsible_department_id`), `default_assignee`, `sla_days`, `sensitive`, `identity_hiding`, `default_priority`, `ai_auto_close_allowed` (`auto_resolution_allowed`), `human_review_required` |
| `grievances` | `grievance_id` (`VARCHAR(30)`) | 800 historical grievances (`GRV-00001`–`GRV-00800`) | `complaint_text`, `category_id`, `department_id`, `broad_location_taluka`, `broad_location_locality`, `submission_date`, `resolution_date`, `status`, `resolution_text`, `citizen_feedback`, `priority`, `sla_days`, `sensitive`, `identity_hiding`, `resolution_actor`, `ai_auto_closed`, `data_origin` (optional) |

### Operational Entities (UUID PKs — Isolated from Historical Records)
- `grievance_drafts` — Editable unsubmitted citizen drafts.
- `operational_grievances` — Confirmed live complaints with unique reference numbers.
- `grievance_status_history` — Append-only status transition log.
- `operational_grievance_assignments` — Department/assignee routing records.
- `operational_incidents` & `incident_members` — Duplicate grouping without deleting/merging individual grievances.
- `operational_audit_logs` — Authoritative internal audit trail.
- `operational_human_reviews` — Mandatory review queue for sensitive/identity-hiding/low-confidence cases.
- `notifications` — Simulated email/SMS/WhatsApp logs (no real messages sent).
- `sla_alerts` — Proactive pre-deadline and breach alerts.
- `workflow_runs` — Checkpointed workflow execution state.
- `action_executions` — Idempotent, policy-checked action execution log.

### RAG Vector Store
- `grievance_embeddings` — Stores `source_type`, `source_id`, `content_hash`, `embedding_model`, `model_version`, `embedding_dimensions`, `embedding` (`Vector(768)` when `USE_PGVECTOR=true`, `JSON` fallback on local Windows PostgreSQL 18), `generated_at`, `updated_at`.
