from sqlalchemy.orm import Session

from app.models.workspace import Workspace


class WorkspaceRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, workspace_id: str) -> Workspace | None:
        return self.db.query(Workspace).filter(Workspace.id == workspace_id).first()

    def get_by_slug(self, slug: str) -> Workspace | None:
        return self.db.query(Workspace).filter(Workspace.slug == slug).first()

    def list_all(self, skip: int = 0, limit: int = 100) -> list[Workspace]:
        return self.db.query(Workspace).offset(skip).limit(limit).all()

    def count(self) -> int:
        return self.db.query(Workspace).count()

    def create(self, workspace: Workspace) -> Workspace:
        self.db.add(workspace)
        self.db.commit()
        self.db.refresh(workspace)
        return workspace

    def update(self, workspace: Workspace) -> Workspace:
        self.db.commit()
        self.db.refresh(workspace)
        return workspace

    def delete(self, workspace: Workspace) -> None:
        self.db.delete(workspace)
        self.db.commit()
