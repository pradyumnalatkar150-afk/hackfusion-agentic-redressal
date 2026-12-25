# hackfusion-agentic-redressal

Repository scaffold for the Hackfusion Agentic Redressal platform.

## Project Structure

```text
hackfusion-agentic-redressal/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── api/
│   │   ├── agents/
│   │   ├── services/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── database/
│   │   └── core/
│   ├── scripts/
│   ├── tests/
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
├── data/
│   ├── grievance_category_master.csv
│   ├── mock_grievance_history.csv
│   └── department_directory.csv
├── docs/
│   ├── architecture.md
│   ├── database-schema.md
│   └── api-contracts.md
├── docker-compose.yml
└── README.md
```

## Quick Start (Backend)

```bash
docker compose up --build
```

Then visit `http://localhost:8000/health` or `http://localhost:8000/docs`.
