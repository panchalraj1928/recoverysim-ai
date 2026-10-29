from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.db.session import get_db
from app.dependencies import get_current_workspace_id, require_role
from app.models.user import User
from app.schemas.incident import IncidentCreate, IncidentResponse, IncidentUpdate
from app.services.incident_service import IncidentService

router = APIRouter()


@router.get("/", response_model=list[IncidentResponse], tags=["Incidents"])
def list_incidents(
    project_id: str | None = Query(None),
    status: str | None = Query(None),
    severity: str | None = Query(None),
    skip: int = 0,
    limit: int = 100,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> list[IncidentResponse]:
    """Lists incidents within the active workspace."""
    service = IncidentService(db)
    incidents = service.list_incidents(
        workspace_id=workspace_id,
        project_id=project_id,
        status=status,
        severity=severity,
        skip=skip,
        limit=limit,
    )
    return [IncidentResponse.model_validate(i) for i in incidents]


@router.post(
    "/", response_model=IncidentResponse, status_code=status.HTTP_201_CREATED, tags=["Incidents"]
)
def create_incident(
    data: IncidentCreate,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> IncidentResponse:
    """Records a new simulated or real incident and generates recovery plan."""
    service = IncidentService(db)
    inc = service.create_incident(workspace_id=workspace_id, data=data)
    return IncidentResponse.model_validate(inc)


@router.get("/{incident_id}", response_model=IncidentResponse, tags=["Incidents"])
def get_incident(
    incident_id: str,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> IncidentResponse:
    """Retrieves an incident with current recovery plan and approval state."""
    service = IncidentService(db)
    inc = service.get_incident(incident_id=incident_id, workspace_id=workspace_id)
    return IncidentResponse.model_validate(inc)


@router.patch("/{incident_id}", response_model=IncidentResponse, tags=["Incidents"])
def update_incident(
    incident_id: str,
    data: IncidentUpdate,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> IncidentResponse:
    """Updates incident status or impact summary."""
    service = IncidentService(db)
    inc = service.update_incident(incident_id=incident_id, workspace_id=workspace_id, data=data)
    return IncidentResponse.model_validate(inc)
