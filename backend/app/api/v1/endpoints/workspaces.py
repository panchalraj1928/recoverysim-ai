from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.db.session import get_db
from app.dependencies import get_current_workspace_id, require_role
from app.models.user import User
from app.schemas.workspace import WorkspaceCreate, WorkspaceResponse, WorkspaceUpdate
from app.services.workspace_service import WorkspaceService

router = APIRouter()


@router.get("/current", response_model=WorkspaceResponse, tags=["Workspaces"])
def get_current_workspace(
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> WorkspaceResponse:
    """Returns details for the caller's active workspace."""
    service = WorkspaceService(db)
    ws = service.get_workspace(workspace_id)
    return WorkspaceResponse.model_validate(ws)


@router.post(
    "/", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED, tags=["Workspaces"]
)
def create_workspace(
    data: WorkspaceCreate,
    current_user: User = Depends(require_role(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> WorkspaceResponse:
    """Creates a new workspace (Admin only)."""
    service = WorkspaceService(db)
    ws = service.create_workspace(data)
    return WorkspaceResponse.model_validate(ws)


@router.patch("/current", response_model=WorkspaceResponse, tags=["Workspaces"])
def update_current_workspace(
    data: WorkspaceUpdate,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> WorkspaceResponse:
    """Updates metadata for current workspace (Admin only)."""
    service = WorkspaceService(db)
    ws = service.update_workspace(workspace_id, data)
    return WorkspaceResponse.model_validate(ws)
