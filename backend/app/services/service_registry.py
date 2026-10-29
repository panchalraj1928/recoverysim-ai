from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError
from app.db.repositories.projects import ProjectRepository
from app.db.repositories.services import ServiceRepository
from app.models.service import Service
from app.schemas.service import ServiceCreate, ServiceUpdate


class ServiceRegistry:
    def __init__(self, db: Session):
        self.repo = ServiceRepository(db)
        self.project_repo = ProjectRepository(db)

    def get_service(self, service_id: str, workspace_id: str) -> Service:
        svc = self.repo.get_by_id(service_id, workspace_id)
        if not svc:
            raise ResourceNotFoundError("Service", service_id)
        return svc

    def list_services(
        self, project_id: str, workspace_id: str, skip: int = 0, limit: int = 100
    ) -> list[Service]:
        # Verify project belongs to workspace
        prj = self.project_repo.get_by_id(project_id, workspace_id)
        if not prj:
            raise ResourceNotFoundError("Project", project_id)
        return self.repo.list_by_project(project_id, workspace_id, skip=skip, limit=limit)

    def register_service(self, workspace_id: str, data: ServiceCreate) -> Service:
        # Validate project ownership
        prj = self.project_repo.get_by_id(data.project_id, workspace_id)
        if not prj:
            raise ResourceNotFoundError("Project", data.project_id)

        svc = Service(
            workspace_id=workspace_id,
            project_id=data.project_id,
            name=data.name,
            service_type=data.service_type,
            health_endpoint=data.health_endpoint,
            criticality=data.criticality,
            metadata_json=data.metadata_json or {},
        )
        return self.repo.create(svc)

    def update_service(self, service_id: str, workspace_id: str, data: ServiceUpdate) -> Service:
        svc = self.get_service(service_id, workspace_id)
        if data.name is not None:
            svc.name = data.name
        if data.service_type is not None:
            svc.service_type = data.service_type
        if data.health_endpoint is not None:
            svc.health_endpoint = data.health_endpoint
        if data.criticality is not None:
            svc.criticality = data.criticality
        if data.metadata_json is not None:
            svc.metadata_json = data.metadata_json
        return self.repo.update(svc)

    def delete_service(self, service_id: str, workspace_id: str) -> None:
        svc = self.get_service(service_id, workspace_id)
        self.repo.delete(svc)
