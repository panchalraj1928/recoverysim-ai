from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class APIResponse(BaseModel, Generic[T]):
    success: bool = True
    data: T | None = None
    message: str | None = None


class MessageResponse(BaseModel):
    message: str
    success: bool = True


class HealthResponse(BaseModel):
    status: str = "healthy"
    version: str = "0.1.0"
    environment: str
    timestamp: str


class ReadinessResponse(BaseModel):
    status: str = "ready"
    database: str = "connected"
    redis: str = "connected"
    simulation_engine: str = "sandboxed"
    timestamp: str
