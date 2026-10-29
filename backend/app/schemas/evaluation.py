from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EvaluationCreate(BaseModel):
    evaluation_type: str
    simulation_id: str | None = None
    incident_id: str | None = None
    score: float = Field(..., ge=0.0, le=1.0)
    metrics: dict[str, Any] = Field(default_factory=dict)
    findings: list[Any] = Field(default_factory=list)


class EvaluationResponse(BaseModel):
    id: str
    workspace_id: str
    simulation_id: str | None = None
    incident_id: str | None = None
    evaluation_type: str
    score: float
    metrics: dict[str, Any] | None = None
    findings: list[Any] | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
