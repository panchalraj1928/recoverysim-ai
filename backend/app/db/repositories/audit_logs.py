from typing import Any

from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog


class AuditLogRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(
        self,
        workspace_id: str,
        action: str,
        resource_type: str,
        resource_id: str,
        user_id: str | None = None,
        details: dict[str, Any] | None = None,
        ip_address: str | None = None,
    ) -> AuditLog:
        audit = AuditLog(
            workspace_id=workspace_id,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details or {},
            ip_address=ip_address,
        )
        self.db.add(audit)
        self.db.commit()
        self.db.refresh(audit)
        return audit

    def list_by_workspace(
        self,
        workspace_id: str,
        action: str | None = None,
        resource_type: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[AuditLog]:
        query = self.db.query(AuditLog).filter(AuditLog.workspace_id == workspace_id)
        if action:
            query = query.filter(AuditLog.action == action)
        if resource_type:
            query = query.filter(AuditLog.resource_type == resource_type)
        return query.order_by(AuditLog.created_at.desc()).offset(skip).limit(limit).all()

    def count_by_workspace(self, workspace_id: str) -> int:
        return self.db.query(AuditLog).filter(AuditLog.workspace_id == workspace_id).count()
