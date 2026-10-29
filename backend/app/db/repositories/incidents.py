from sqlalchemy.orm import Session

from app.models.incident import Incident


class IncidentRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, incident_id: str, workspace_id: str) -> Incident | None:
        return (
            self.db.query(Incident)
            .filter(Incident.id == incident_id, Incident.workspace_id == workspace_id)
            .first()
        )

    def list_by_workspace(
        self,
        workspace_id: str,
        project_id: str | None = None,
        status: str | None = None,
        severity: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Incident]:
        query = self.db.query(Incident).filter(Incident.workspace_id == workspace_id)
        if project_id:
            query = query.filter(Incident.project_id == project_id)
        if status:
            query = query.filter(Incident.status == status)
        if severity:
            query = query.filter(Incident.severity == severity)
        return query.order_by(Incident.created_at.desc()).offset(skip).limit(limit).all()

    def count_by_workspace(
        self,
        workspace_id: str,
        project_id: str | None = None,
        status: str | None = None,
        severity: str | None = None,
    ) -> int:
        query = self.db.query(Incident).filter(Incident.workspace_id == workspace_id)
        if project_id:
            query = query.filter(Incident.project_id == project_id)
        if status:
            query = query.filter(Incident.status == status)
        if severity:
            query = query.filter(Incident.severity == severity)
        return query.count()

    def create(self, incident: Incident) -> Incident:
        self.db.add(incident)
        self.db.commit()
        self.db.refresh(incident)
        return incident

    def update(self, incident: Incident) -> Incident:
        self.db.commit()
        self.db.refresh(incident)
        return incident
