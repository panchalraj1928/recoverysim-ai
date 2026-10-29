from sqlalchemy.orm import Session

from app.models.service import Service


class ServiceRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, service_id: str, workspace_id: str) -> Service | None:
        return (
            self.db.query(Service)
            .filter(Service.id == service_id, Service.workspace_id == workspace_id)
            .first()
        )

    def list_by_project(
        self, project_id: str, workspace_id: str, skip: int = 0, limit: int = 100
    ) -> list[Service]:
        return (
            self.db.query(Service)
            .filter(Service.project_id == project_id, Service.workspace_id == workspace_id)
            .offset(skip)
            .limit(limit)
            .all()
        )

    def count_by_project(self, project_id: str, workspace_id: str) -> int:
        return (
            self.db.query(Service)
            .filter(Service.project_id == project_id, Service.workspace_id == workspace_id)
            .count()
        )

    def create(self, service: Service) -> Service:
        self.db.add(service)
        self.db.commit()
        self.db.refresh(service)
        return service

    def update(self, service: Service) -> Service:
        self.db.commit()
        self.db.refresh(service)
        return service

    def delete(self, service: Service) -> None:
        self.db.delete(service)
        self.db.commit()
