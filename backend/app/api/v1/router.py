from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    audit_logs,
    auth,
    chat,
    documents,
    evaluations,
    health,
    incidents,
    ingestion,
    knowledge,
    onboarding,
    projects,
    readiness,
    recovery,
    runbooks,
    services,
    simulations,
    users,
    workspaces,
)

api_v1_router = APIRouter()

# Health & Readiness probes
api_v1_router.include_router(health.router)
api_v1_router.include_router(readiness.router)

# Core, Auth & Onboarding
api_v1_router.include_router(auth.router, prefix="/auth")
api_v1_router.include_router(onboarding.router, prefix="/onboarding")
api_v1_router.include_router(users.router, prefix="/users")
api_v1_router.include_router(workspaces.router, prefix="/workspaces")
api_v1_router.include_router(projects.router, prefix="/projects")
api_v1_router.include_router(services.router, prefix="/services")

# RAG & Runbooks
api_v1_router.include_router(runbooks.router, prefix="/runbooks")
api_v1_router.include_router(documents.router, prefix="/documents")
api_v1_router.include_router(ingestion.router, prefix="/ingestion")
api_v1_router.include_router(knowledge.router, prefix="/knowledge")
api_v1_router.include_router(chat.router, prefix="/chat")

# Simulations, Incidents, Recovery
api_v1_router.include_router(simulations.router, prefix="/simulations")
api_v1_router.include_router(incidents.router, prefix="/incidents")
api_v1_router.include_router(recovery.router, prefix="/recovery")

# Evaluations, Audits, Admin
api_v1_router.include_router(evaluations.router, prefix="/evaluations")
api_v1_router.include_router(audit_logs.router, prefix="/audit-logs")
api_v1_router.include_router(admin.router, prefix="/admin")
