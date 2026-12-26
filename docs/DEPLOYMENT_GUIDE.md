# GrievAI — Deployment Guide

> **Note:** No production URL has been deployed or claimed yet. Deploy only when you have provisioned hosting accounts and environment secrets.

## Recommended Hosting Stack

| Layer | Provider | Compatibility Note |
| :--- | :--- | :--- |
| **Database** | Neon / Supabase / Railway Postgres | Verify `CREATE EXTENSION vector;` (`pgvector`) is enabled. |
| **Backend** | Render / Railway (Docker) | Uses `backend/Dockerfile`; set `USE_PGVECTOR=true`. |
| **Frontend** | Vercel | Root directory: `frontend/`; set `NEXT_PUBLIC_API_BASE_URL` to deployed backend URL. |

## Required Backend Environment Variables

- `DATABASE_URL` (`postgresql+psycopg://...`)
- `USE_PGVECTOR=true` (when `pgvector` extension is available)
- `CORS_ORIGINS=https://your-frontend.vercel.app`
- `GEMINI_API_KEY` (required for live multilingual text extraction & embeddings)
- `SARVAM_API_KEY` or `OPENAI_API_KEY` (required for live voice transcription)
- `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` (optional)

Never commit `.env` files or expose backend API keys in `NEXT_PUBLIC_*` frontend variables.

## Startup Migration Procedure

Run before starting the API server:

```bash
alembic upgrade head
```

## Backup & Recovery

- Use managed Postgres daily snapshots (or `pg_dump hackfusion_db > backup.sql`).
- Demo resets (`POST /api/v1/demo/reset`) delete only `DEMO-` operational records and never touch real or imported historical data.
