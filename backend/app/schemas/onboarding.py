from pydantic import BaseModel, ConfigDict, Field


class OnboardingWorkspaceRequest(BaseModel):
    workspace_name: str = Field(
        ..., min_length=2, max_length=128, description="Name of the initial workspace"
    )
    workspace_slug: str | None = Field(
        None, min_length=2, max_length=128, description="URL-friendly workspace identifier"
    )
    full_name: str | None = Field(None, max_length=255, description="Full name of the user")


class OnboardingResponse(BaseModel):
    user_id: str
    workspace_id: str
    workspace_name: str
    workspace_slug: str
    role: str
    email: str
    already_onboarded: bool = False

    model_config = ConfigDict(from_attributes=True)
