from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.repositories.users import UserRepository
from app.db.repositories.workspaces import WorkspaceRepository
from app.db.session import get_db
from app.dependencies import get_current_admin_user
from app.models.user import User

router = APIRouter()


@router.get("/system-info", tags=["Admin"])
def get_system_info(
    admin_user: User = Depends(get_current_admin_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Returns platform diagnostic data and workspace counts (Admin only)."""
    ws_repo = WorkspaceRepository(db)
    user_repo = UserRepository(db)

    return {
        "environment": settings.ENVIRONMENT,
        "debug": settings.DEBUG,
        "simulation_enabled": settings.SIMULATION_ENABLED,
        "llm_provider": settings.LLM_PROVIDER,
        "embedding_provider": settings.EMBEDDING_PROVIDER,
        "embedding_dimensions": settings.EMBEDDING_DIMENSIONS,
        "total_workspaces": ws_repo.count(),
        "total_users_in_admin_workspace": user_repo.count_by_workspace(admin_user.workspace_id),
    }
