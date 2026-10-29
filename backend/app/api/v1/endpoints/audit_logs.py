from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.db.session import get_db
from app.dependencies import get_current_workspace_id, require_role
from app.models.user import User
from app.schemas.audit_log import AuditLogResponse
from app.services.audit_service import AuditService

router = APIRouter()


@router.get("/", response_model=list[AuditLogResponse], tags=["Audit"])
def list_audit_logs(
    action: str | None = Query(None),
    resource_type: str | None = Query(None),
    skip: int = 0,
    limit: int = 100,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> list[AuditLogResponse]:
    """Retrieves immutable audit trail entries for the workspace."""
    service = AuditService(db)
    logs = service.list_logs(
        workspace_id=workspace_id,
        action=action,
        resource_type=resource_type,
        skip=skip,
        limit=limit,
    )
    return [AuditLogResponse.model_validate(log) for log in logs]
