from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.db.session import get_db
from app.dependencies import get_current_workspace_id, require_role
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.runbook import RunbookCreate, RunbookResponse, RunbookUpdate
from app.services.runbook_service import RunbookService

router = APIRouter()


@router.get("/", response_model=list[RunbookResponse], tags=["Runbooks"])
def list_runbooks(
    skip: int = 0,
    limit: int = 100,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> list[RunbookResponse]:
    """Lists operational runbooks within the workspace."""
    service = RunbookService(db)
    runbooks = service.list_runbooks(workspace_id=workspace_id, skip=skip, limit=limit)
    return [RunbookResponse.model_validate(r) for r in runbooks]


@router.post(
    "/", response_model=RunbookResponse, status_code=status.HTTP_201_CREATED, tags=["Runbooks"]
)
def create_runbook(
    data: RunbookCreate,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> RunbookResponse:
    """Creates a new disaster recovery runbook."""
    service = RunbookService(db)
    rbk = service.create_runbook(workspace_id=workspace_id, data=data)
    return RunbookResponse.model_validate(rbk)


@router.get("/{runbook_id}", response_model=RunbookResponse, tags=["Runbooks"])
def get_runbook(
    runbook_id: str,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> RunbookResponse:
    """Retrieves a runbook by ID."""
    service = RunbookService(db)
    rbk = service.get_runbook(runbook_id=runbook_id, workspace_id=workspace_id)
    return RunbookResponse.model_validate(rbk)


@router.patch("/{runbook_id}", response_model=RunbookResponse, tags=["Runbooks"])
def update_runbook(
    runbook_id: str,
    data: RunbookUpdate,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> RunbookResponse:
    """Updates runbook procedure steps."""
    service = RunbookService(db)
    rbk = service.update_runbook(runbook_id=runbook_id, workspace_id=workspace_id, data=data)
    return RunbookResponse.model_validate(rbk)


@router.delete("/{runbook_id}", response_model=MessageResponse, tags=["Runbooks"])
def delete_runbook(
    runbook_id: str,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Deletes a runbook within the workspace."""
    service = RunbookService(db)
    service.delete_runbook(runbook_id=runbook_id, workspace_id=workspace_id)
    return MessageResponse(message=f"Runbook '{runbook_id}' deleted successfully.")
