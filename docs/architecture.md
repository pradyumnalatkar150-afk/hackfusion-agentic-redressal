# Architecture

Overview of the Hackfusion Agentic Redressal system.

## Components

- **Frontend** (`frontend/`): Citizen and officer web interface.
- **Backend** (`backend/app/`): FastAPI service hosting:
  - `api/` — HTTP route handlers
  - `agents/` — Agentic triage, routing, and resolution workflows
  - `services/` — Business logic and external integrations
  - `models/` — Database ORM models
  - `schemas/` — Pydantic request/response schemas
  - `database/` — Database engine, session management, and migrations
  - `core/` — Configuration, logging, and security utilities
- **Data** (`data/`): Reference CSV datasets for categories, departments, and mock grievance history.
