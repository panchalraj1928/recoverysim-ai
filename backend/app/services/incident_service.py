from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError
from app.db.repositories.incidents import IncidentRepository
from app.db.repositories.projects import ProjectRepository
from app.models.incident import Incident
from app.recovery.planner import RecoveryPlanner
from app.schemas.incident import IncidentCreate, IncidentUpdate
from app.utils.ids import generate_incident_id


class IncidentService:
    def __init__(self, db: Session):
        self.repo = IncidentRepository(db)
        self.project_repo = ProjectRepository(db)

    def get_incident(self, incident_id: str, workspace_id: str) -> Incident:
        inc = self.repo.get_by_id(incident_id, workspace_id)
        if not inc:
            raise ResourceNotFoundError("Incident", incident_id)
        return inc

    def list_incidents(
        self,
        workspace_id: str,
        project_id: str | None = None,
        status: str | None = None,
        severity: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Incident]:
        return self.repo.list_by_workspace(
            workspace_id=workspace_id,
            project_id=project_id,
            status=status,
            severity=severity,
            skip=skip,
            limit=limit,
        )

    def create_incident(self, workspace_id: str, data: IncidentCreate) -> Incident:
        prj = self.project_repo.get_by_id(data.project_id, workspace_id)
        if not prj:
            raise ResourceNotFoundError("Project", data.project_id)

        incident_id = generate_incident_id()
        inc = Incident(
            id=incident_id,
            workspace_id=workspace_id,
            project_id=data.project_id,
            title=data.title,
            severity=data.severity.value,
            status="open",
            description=data.description,
            impact_summary=data.impact_summary,
            approval_status="pending_approval",
        )
        # Generate initial evidence-based recovery plan
        plan = RecoveryPlanner.create_plan(
            incident_id=incident_id,
            severity=inc.severity,
            impact_summary=inc.impact_summary,
        )
        inc.recovery_plan = plan.model_dump()
        return self.repo.create(inc)

    def update_incident(
        self, incident_id: str, workspace_id: str, data: IncidentUpdate
    ) -> Incident:
        inc = self.get_incident(incident_id, workspace_id)
        if data.title is not None:
            inc.title = data.title
        if data.severity is not None:
            inc.severity = data.severity.value
        if data.status is not None:
            inc.status = data.status.value
        if data.description is not None:
            inc.description = data.description
        if data.impact_summary is not None:
            inc.impact_summary = data.impact_summary
        return self.repo.update(inc)
