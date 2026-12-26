# GrievAI — Known Limitations & Top 5 Remaining Weaknesses

## Five Biggest Weaknesses Remaining

1. **No Authentication / RBAC Middleware:** Officer routes (`/officer`, `/api/v1/reviews`, `/api/v1/audit-logs`, `/api/v1/actions/execute`) are currently open in local development.
2. **Real 30-row `grievance_category_master.csv` Pending:** `data/grievance_category_master.csv` still holds the 3-row scaffold placeholder, causing `scripts/validate_datasets.py` to roll back on the expected count check (`30`). Demo Mode seeds starter categories (`C001`, `C003`, `C017`) automatically.
3. **Windows PostgreSQL 18 Without Native `pgvector`:** Local Windows uses the `JSON` fallback column for embeddings (`USE_PGVECTOR=false`). Use Docker (`pgvector/pgvector:pg16`) or Neon/Supabase for native HNSW/IVFFlat vector indexing.
4. **In-Memory Demo Run Index & Local Trace Buffer:** `_DEMO_RUNS` and `_LOCAL_TRACES` reset on backend restart (while PostgreSQL rows remain persisted).
5. **External API Keys Required for Live AI:** Gemini (`GEMINI_API_KEY`), Sarvam AI (`SARVAM_API_KEY`), and Langfuse keys must be supplied in `backend/.env` for live cloud inference; offline unit tests and Demo Mode use deterministic stubs.

## Recovery Instructions If Live Providers Fail

- **Internet / Gemini down:** Use the Judge Demo Centre (`/demo`) — Scenarios A–E execute deterministically offline without live LLM calls.
- **Langfuse down:** Workflows continue cleanly using the built-in local sanitized trace viewer (`GET /api/v1/observability/traces`).
