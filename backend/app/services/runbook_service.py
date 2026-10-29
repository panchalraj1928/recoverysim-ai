from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError
from app.db.repositories.runbooks import RunbookRepository
from app.models.runbook import Runbook
from app.schemas.runbook import RunbookCreate, RunbookUpdate


class RunbookService:
    def __init__(self, db: Session):
        self.repo = RunbookRepository(db)

    def get_runbook(self, runbook_id: str, workspace_id: str) -> Runbook:
        rbk = self.repo.get_by_id(runbook_id, workspace_id)
        if not rbk:
            raise ResourceNotFoundError("Runbook", runbook_id)
        return rbk

    def list_runbooks(self, workspace_id: str, skip: int = 0, limit: int = 100) -> list[Runbook]:
        return self.repo.list_by_workspace(workspace_id, skip=skip, limit=limit)

    def create_runbook(self, workspace_id: str, data: RunbookCreate) -> Runbook:
        rbk = Runbook(
            workspace_id=workspace_id,
            title=data.title,
            description=data.description,
            steps=[step.model_dump() for step in data.steps],
            service_id=data.service_id,
            is_automated=data.is_automated,
        )
        return self.repo.create(rbk)

    def update_runbook(self, runbook_id: str, workspace_id: str, data: RunbookUpdate) -> Runbook:
        rbk = self.get_runbook(runbook_id, workspace_id)
        if data.title is not None:
            rbk.title = data.title
        if data.description is not None:
            rbk.description = data.description
        if data.steps is not None:
            rbk.steps = [step.model_dump() for step in data.steps]
        if data.service_id is not None:
            rbk.service_id = data.service_id
        if data.is_automated is not None:
            rbk.is_automated = data.is_automated
        return self.repo.update(rbk)

    def delete_runbook(self, runbook_id: str, workspace_id: str) -> None:
        rbk = self.get_runbook(runbook_id, workspace_id)
        self.repo.delete(rbk)
