from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import IncidentSeverity, IncidentStatus, RecoveryPlanStatus


class IncidentBase(BaseModel):
    title: str = Field(..., min_length=2, max_length=255)
    severity: IncidentSeverity = IncidentSeverity.HIGH
    description: str | None = None
    impact_summary: str | None = None


class IncidentCreate(IncidentBase):
    project_id: str


class IncidentUpdate(BaseModel):
    title: str | None = Field(None, min_length=2, max_length=255)
    severity: IncidentSeverity | None = None
    status: IncidentStatus | None = None
    description: str | None = None
    impact_summary: str | None = None


class IncidentResponse(IncidentBase):
    id: str
    workspace_id: str
    project_id: str
    status: IncidentStatus
    recovery_plan: dict[str, Any] | None = None
    approval_status: RecoveryPlanStatus
    approved_by: str | None = None
    approved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
