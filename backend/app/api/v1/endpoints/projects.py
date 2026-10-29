from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.db.session import get_db
from app.dependencies import get_current_workspace_id, require_role
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.project import ProjectCreate, ProjectResponse, ProjectUpdate
from app.services.project_service import ProjectService

router = APIRouter()


@router.get("/", response_model=list[ProjectResponse], tags=["Projects"])
def list_projects(
    skip: int = 0,
    limit: int = 100,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> list[ProjectResponse]:
    """Lists all projects within the active workspace."""
    service = ProjectService(db)
    projects = service.list_projects(workspace_id=workspace_id, skip=skip, limit=limit)
    return [ProjectResponse.model_validate(p) for p in projects]


@router.post(
    "/", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED, tags=["Projects"]
)
def create_project(
    data: ProjectCreate,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Creates a new project in the workspace."""
    service = ProjectService(db)
    prj = service.create_project(workspace_id=workspace_id, data=data)
    return ProjectResponse.model_validate(prj)


@router.get("/{project_id}", response_model=ProjectResponse, tags=["Projects"])
def get_project(
    project_id: str,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Retrieves a single project by ID."""
    service = ProjectService(db)
    prj = service.get_project(project_id=project_id, workspace_id=workspace_id)
    return ProjectResponse.model_validate(prj)


@router.patch("/{project_id}", response_model=ProjectResponse, tags=["Projects"])
def update_project(
    project_id: str,
    data: ProjectUpdate,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Updates project configuration."""
    service = ProjectService(db)
    prj = service.update_project(project_id=project_id, workspace_id=workspace_id, data=data)
    return ProjectResponse.model_validate(prj)


@router.delete("/{project_id}", response_model=MessageResponse, tags=["Projects"])
def delete_project(
    project_id: str,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Deletes a project within the workspace."""
    service = ProjectService(db)
    service.delete_project(project_id=project_id, workspace_id=workspace_id)
    return MessageResponse(message=f"Project '{project_id}' deleted successfully.")
