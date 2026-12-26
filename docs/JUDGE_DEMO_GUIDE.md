# GrievAI — Judge Demo Guide

The Judge Demo Centre (`/demo`) runs five deterministic, synthetic scenarios tagged with `DEMO-` reference numbers.

## Scenarios

| Code | ID | What It Demonstrates |
| :--- | :--- | :--- |
| **A** | `scenario-a` | Normal civic grievance routed automatically with policy clearance and simulated notification. |
| **B** | `scenario-b` | Sensitive safety grievance paused at `WAITING_HUMAN_REVIEW`; **never** auto-resolved or auto-closed. |
| **C** | `scenario-c` | Two related water-leak complaints grouped under a shared incident while preserving both individual references. |
| **D** | `scenario-d` | High/Critical SLA breach risk with explainable score and proactive `SLAAlert`. |
| **E** | `scenario-e` | Marathi complaint extracted into structured fields and held as an unsubmitted draft awaiting citizen confirmation. |

## API Endpoints

- `GET /api/v1/demo/scenarios`
- `POST /api/v1/demo/scenarios/{scenario_id}/run`
- `POST /api/v1/demo/reset` *(deletes ONLY `DEMO-` records)*
- `GET /api/v1/demo/runs`
- `GET /api/v1/demo/runs/{run_id}`

## Resetting Demo Data

Click **Reset Demo Data** on `/demo` or call `POST /api/v1/demo/reset`. Non-demo operational grievances and imported historical records are never touched.
