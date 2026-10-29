from sqlalchemy.orm import Session

from app.models.project import Project


class ProjectRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, project_id: str, workspace_id: str) -> Project | None:
        return (
            self.db.query(Project)
            .filter(Project.id == project_id, Project.workspace_id == workspace_id)
            .first()
        )

    def get_by_slug(self, slug: str, workspace_id: str) -> Project | None:
        return (
            self.db.query(Project)
            .filter(Project.slug == slug, Project.workspace_id == workspace_id)
            .first()
        )

    def list_by_workspace(
        self, workspace_id: str, skip: int = 0, limit: int = 100
    ) -> list[Project]:
        return (
            self.db.query(Project)
            .filter(Project.workspace_id == workspace_id)
            .offset(skip)
            .limit(limit)
            .all()
        )

    def count_by_workspace(self, workspace_id: str) -> int:
        return self.db.query(Project).filter(Project.workspace_id == workspace_id).count()

    def create(self, project: Project) -> Project:
        self.db.add(project)
        self.db.commit()
        self.db.refresh(project)
        return project

    def update(self, project: Project) -> Project:
        self.db.commit()
        self.db.refresh(project)
        return project

    def delete(self, project: Project) -> None:
        self.db.delete(project)
        self.db.commit()
