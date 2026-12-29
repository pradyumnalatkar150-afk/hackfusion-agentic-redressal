from fastapi import APIRouter

from app.api.v1 import (
    actions,
    auth,
    demo,
    drafts,
    grievances,
    health,
    history,
    incidents,
    intake,
    metrics,
    officer,
    rag,
    reference,
    sla,
    voice,
    workflows,
)

api_router = APIRouter(prefix="/api/v1")

# Static routes before parameterized /grievances/{grievance_id}
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(reference.router)
api_router.include_router(history.router)
api_router.include_router(metrics.router)
api_router.include_router(intake.router)
api_router.include_router(voice.router)
api_router.include_router(rag.router)
api_router.include_router(incidents.router)
api_router.include_router(sla.router)
api_router.include_router(workflows.router)
api_router.include_router(actions.router)
api_router.include_router(officer.router)
api_router.include_router(demo.router)
api_router.include_router(drafts.router)
api_router.include_router(grievances.router)
