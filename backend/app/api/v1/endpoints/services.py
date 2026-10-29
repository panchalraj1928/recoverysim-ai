from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.db.session import get_db
from app.dependencies import get_current_workspace_id, require_role
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.service import ServiceCreate, ServiceResponse, ServiceUpdate
from app.services.service_registry import ServiceRegistry

router = APIRouter()


@router.get("/", response_model=list[ServiceResponse], tags=["Services"])
def list_services(
    project_id: str = Query(..., description="Project ID to query services for"),
    skip: int = 0,
    limit: int = 100,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> list[ServiceResponse]:
    """Lists registered services under a specified project."""
    service_reg = ServiceRegistry(db)
    svcs = service_reg.list_services(
        project_id=project_id, workspace_id=workspace_id, skip=skip, limit=limit
    )
    return [ServiceResponse.model_validate(s) for s in svcs]


@router.post(
    "/", response_model=ServiceResponse, status_code=status.HTTP_201_CREATED, tags=["Services"]
)
def register_service(
    data: ServiceCreate,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> ServiceResponse:
    """Registers a new service under reliability monitoring."""
    service_reg = ServiceRegistry(db)
    svc = service_reg.register_service(workspace_id=workspace_id, data=data)
    return ServiceResponse.model_validate(svc)


@router.get("/{service_id}", response_model=ServiceResponse, tags=["Services"])
def get_service(
    service_id: str,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> ServiceResponse:
    """Retrieves service details by ID."""
    service_reg = ServiceRegistry(db)
    svc = service_reg.get_service(service_id=service_id, workspace_id=workspace_id)
    return ServiceResponse.model_validate(svc)


@router.patch("/{service_id}", response_model=ServiceResponse, tags=["Services"])
def update_service(
    service_id: str,
    data: ServiceUpdate,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> ServiceResponse:
    """Updates service configuration."""
    service_reg = ServiceRegistry(db)
    svc = service_reg.update_service(service_id=service_id, workspace_id=workspace_id, data=data)
    return ServiceResponse.model_validate(svc)


@router.delete("/{service_id}", response_model=MessageResponse, tags=["Services"])
def delete_service(
    service_id: str,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Deletes a service from monitoring within the workspace."""
    service_reg = ServiceRegistry(db)
    service_reg.delete_service(service_id=service_id, workspace_id=workspace_id)
    return MessageResponse(message=f"Service '{service_id}' deleted successfully.")
