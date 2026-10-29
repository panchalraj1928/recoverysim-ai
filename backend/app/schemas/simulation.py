from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import SimulationScenarioType, SimulationStatus


class SimulationCreate(BaseModel):
    project_id: str
    scenario_type: SimulationScenarioType
    parameters: dict[str, Any] | None = Field(default_factory=dict)


class SimulationResponse(BaseModel):
    id: str
    workspace_id: str
    project_id: str
    scenario_type: str
    status: SimulationStatus
    parameters: dict[str, Any] | None = None
    results: dict[str, Any] | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SimulationReportResponse(BaseModel):
    simulation_id: str
    scenario_type: str
    status: str
    duration_seconds: float
    expected_outcome: str
    actual_outcome: str
    match: bool
    metrics: dict[str, Any]
    recommendations: list[str]
