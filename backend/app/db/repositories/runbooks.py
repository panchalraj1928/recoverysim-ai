from sqlalchemy.orm import Session

from app.models.runbook import Runbook


class RunbookRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, runbook_id: str, workspace_id: str) -> Runbook | None:
        return (
            self.db.query(Runbook)
            .filter(Runbook.id == runbook_id, Runbook.workspace_id == workspace_id)
            .first()
        )

    def list_by_workspace(
        self, workspace_id: str, skip: int = 0, limit: int = 100
    ) -> list[Runbook]:
        return (
            self.db.query(Runbook)
            .filter(Runbook.workspace_id == workspace_id)
            .order_by(Runbook.created_at.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

    def count_by_workspace(self, workspace_id: str) -> int:
        return self.db.query(Runbook).filter(Runbook.workspace_id == workspace_id).count()

    def create(self, runbook: Runbook) -> Runbook:
        self.db.add(runbook)
        self.db.commit()
        self.db.refresh(runbook)
        return runbook

    def update(self, runbook: Runbook) -> Runbook:
        self.db.commit()
        self.db.refresh(runbook)
        return runbook

    def delete(self, runbook: Runbook) -> None:
        self.db.delete(runbook)
        self.db.commit()
