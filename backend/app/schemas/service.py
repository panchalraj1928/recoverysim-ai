from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ServiceBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=128)
    service_type: str = Field(default="api", max_length=64)
    health_endpoint: str | None = None
    criticality: str = Field(default="tier_1", max_length=32)
    metadata_json: dict[str, Any] | None = None


class ServiceCreate(ServiceBase):
    project_id: str


class ServiceUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=128)
    service_type: str | None = None
    health_endpoint: str | None = None
    criticality: str | None = None
    metadata_json: dict[str, Any] | None = None


class ServiceResponse(ServiceBase):
    id: str
    workspace_id: str
    project_id: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
