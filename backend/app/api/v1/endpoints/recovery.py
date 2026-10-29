from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.db.session import get_db
from app.dependencies import get_current_workspace_id, require_role
from app.models.user import User
from app.schemas.incident import IncidentResponse
from app.schemas.recovery import (
    RecoveryApprovalRequest,
    RecoveryExecutionResponse,
    RecoveryPlan,
    RecoveryRollbackRequest,
)
from app.services.recovery_service import RecoveryService

router = APIRouter()


@router.post("/{incident_id}/plan", response_model=RecoveryPlan, tags=["Recovery"])
def generate_recovery_plan(
    incident_id: str,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> RecoveryPlan:
    """Generates an evidence-grounded recovery plan based on incident context and runbooks."""
    service = RecoveryService(db)
    return service.generate_plan(incident_id=incident_id, workspace_id=workspace_id)


@router.post("/{incident_id}/approve", response_model=IncidentResponse, tags=["Recovery"])
def approve_recovery_plan(
    incident_id: str,
    request: RecoveryApprovalRequest,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> IncidentResponse:
    """Explicit human authorization gate required prior to executing recovery actions."""
    service = RecoveryService(db)
    inc = service.approve_plan(
        incident_id=incident_id,
        workspace_id=workspace_id,
        request=request,
        user_id=current_user.id,
    )
    return IncidentResponse.model_validate(inc)


@router.post("/{incident_id}/execute", response_model=RecoveryExecutionResponse, tags=["Recovery"])
def execute_recovery_plan(
    incident_id: str,
    dry_run: bool = Query(default=True, description="Dry-run execution adapter (default: True)"),
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> RecoveryExecutionResponse:
    """Executes authorized recovery actions and runs post-recovery verification."""
    service = RecoveryService(db)
    return service.execute_plan(
        incident_id=incident_id,
        workspace_id=workspace_id,
        dry_run=dry_run,
    )


@router.post("/{incident_id}/rollback", tags=["Recovery"])
def rollback_recovery_plan(
    incident_id: str,
    request: RecoveryRollbackRequest,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Rolls back an executed recovery action when verification criteria fails."""
    service = RecoveryService(db)
    return service.rollback_plan(
        incident_id=incident_id,
        workspace_id=workspace_id,
        request=request,
    )
