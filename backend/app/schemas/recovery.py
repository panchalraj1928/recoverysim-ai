from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.core.constants import RecoveryPlanStatus


class RecoveryAction(BaseModel):
    action_id: str
    action_type: (
        str  # restart_service, scale_replicas, failover_db, rollback_deployment, clear_cache
    )
    target_service: str
    description: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    risk_level: str = "low"  # low, medium, high


class RecoveryPlan(BaseModel):
    plan_id: str
    incident_id: str
    actions: list[RecoveryAction]
    estimated_recovery_time_seconds: int = 120
    requires_human_approval: bool = True
    status: RecoveryPlanStatus = RecoveryPlanStatus.PENDING_APPROVAL


class RecoveryApprovalRequest(BaseModel):
    incident_id: str
    approve: bool
    reasoning: str | None = None


class RecoveryExecutionResponse(BaseModel):
    execution_id: str
    incident_id: str
    status: str
    executed_actions: list[dict[str, Any]]
    verified_restored: bool
    verification_details: dict[str, Any]
    completed_at: datetime


class RecoveryRollbackRequest(BaseModel):
    incident_id: str
    execution_id: str
    reason: str
