from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError, ValidationFailedError
from app.db.repositories.workspaces import WorkspaceRepository
from app.models.workspace import Workspace
from app.schemas.workspace import WorkspaceCreate, WorkspaceUpdate


class WorkspaceService:
    def __init__(self, db: Session):
        self.repo = WorkspaceRepository(db)

    def get_workspace(self, workspace_id: str) -> Workspace:
        ws = self.repo.get_by_id(workspace_id)
        if not ws:
            raise ResourceNotFoundError("Workspace", workspace_id)
        return ws

    def get_by_slug(self, slug: str) -> Workspace | None:
        return self.repo.get_by_slug(slug)

    def list_workspaces(self, skip: int = 0, limit: int = 100) -> list[Workspace]:
        return self.repo.list_all(skip=skip, limit=limit)

    def create_workspace(self, data: WorkspaceCreate) -> Workspace:
        existing = self.repo.get_by_slug(data.slug)
        if existing:
            raise ValidationFailedError(f"Workspace slug '{data.slug}' is already taken.")

        ws = Workspace(
            name=data.name,
            slug=data.slug,
            description=data.description,
            is_active=data.is_active,
        )
        return self.repo.create(ws)

    def update_workspace(self, workspace_id: str, data: WorkspaceUpdate) -> Workspace:
        ws = self.get_workspace(workspace_id)
        if data.name is not None:
            ws.name = data.name
        if data.description is not None:
            ws.description = data.description
        if data.is_active is not None:
            ws.is_active = data.is_active
        return self.repo.update(ws)
