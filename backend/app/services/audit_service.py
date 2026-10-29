from typing import Any

from sqlalchemy.orm import Session

from app.db.repositories.audit_logs import AuditLogRepository
from app.models.audit_log import AuditLog


class AuditService:
    def __init__(self, db: Session):
        self.repo = AuditLogRepository(db)

    def log_action(
        self,
        workspace_id: str,
        action: str,
        resource_type: str,
        resource_id: str,
        user_id: str | None = None,
        details: dict[str, Any] | None = None,
        ip_address: str | None = None,
    ) -> AuditLog:
        return self.repo.create(
            workspace_id=workspace_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            user_id=user_id,
            details=details,
            ip_address=ip_address,
        )

    def list_logs(
        self,
        workspace_id: str,
        action: str | None = None,
        resource_type: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[AuditLog]:
        return self.repo.list_by_workspace(
            workspace_id=workspace_id,
            action=action,
            resource_type=resource_type,
            skip=skip,
            limit=limit,
        )
