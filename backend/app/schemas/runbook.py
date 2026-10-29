from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RunbookStep(BaseModel):
    step_number: int
    title: str
    description: str | None = None
    action_type: str = "manual"  # manual, automated, verification
    command_or_instructions: str
    expected_outcome: str | None = None


class RunbookBase(BaseModel):
    title: str = Field(..., min_length=2, max_length=255)
    description: str | None = None
    steps: list[RunbookStep] = []
    service_id: str | None = None
    is_automated: bool = False


class RunbookCreate(RunbookBase):
    pass


class RunbookUpdate(BaseModel):
    title: str | None = Field(None, min_length=2, max_length=255)
    description: str | None = None
    steps: list[RunbookStep] | None = None
    service_id: str | None = None
    is_automated: bool | None = None


class RunbookResponse(RunbookBase):
    id: str
    workspace_id: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
