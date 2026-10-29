from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError, ValidationFailedError
from app.db.repositories.projects import ProjectRepository
from app.models.project import Project
from app.schemas.project import ProjectCreate, ProjectUpdate


class ProjectService:
    def __init__(self, db: Session):
        self.repo = ProjectRepository(db)

    def get_project(self, project_id: str, workspace_id: str) -> Project:
        prj = self.repo.get_by_id(project_id, workspace_id)
        if not prj:
            raise ResourceNotFoundError("Project", project_id)
        return prj

    def list_projects(self, workspace_id: str, skip: int = 0, limit: int = 100) -> list[Project]:
        return self.repo.list_by_workspace(workspace_id, skip=skip, limit=limit)

    def create_project(self, workspace_id: str, data: ProjectCreate) -> Project:
        existing = self.repo.get_by_slug(data.slug, workspace_id)
        if existing:
            raise ValidationFailedError(
                f"Project slug '{data.slug}' already exists in this workspace."
            )

        prj = Project(
            workspace_id=workspace_id,
            name=data.name,
            slug=data.slug,
            description=data.description,
            environment=data.environment,
        )
        return self.repo.create(prj)

    def update_project(self, project_id: str, workspace_id: str, data: ProjectUpdate) -> Project:
        prj = self.get_project(project_id, workspace_id)
        if data.name is not None:
            prj.name = data.name
        if data.description is not None:
            prj.description = data.description
        if data.environment is not None:
            prj.environment = data.environment
        return self.repo.update(prj)

    def delete_project(self, project_id: str, workspace_id: str) -> None:
        prj = self.get_project(project_id, workspace_id)
        self.repo.delete(prj)
