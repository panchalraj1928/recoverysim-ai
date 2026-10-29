from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.incident import Incident
from app.models.project import Project
from app.models.service import Service
from app.utils.hashing import compute_sha256
from app.utils.ids import generate_prefixed_id


class TestFactory:
    @staticmethod
    def create_project(
        db: Session, workspace_id: str, name: str = "Demo Project", environment: str = "staging"
    ) -> Project:
        slug = f"proj-{generate_prefixed_id('p')[:8]}"
        prj = Project(
            workspace_id=workspace_id,
            name=name,
            slug=slug,
            environment=environment,
        )
        db.add(prj)
        db.commit()
        db.refresh(prj)
        return prj

    @staticmethod
    def create_service(
        db: Session, project_id: str, workspace_id: str | None = None, name: str = "Payments API"
    ) -> Service:
        if not workspace_id:
            prj = db.query(Project).filter(Project.id == project_id).first()
            workspace_id = prj.workspace_id if prj else "ws_default"
        svc = Service(
            workspace_id=workspace_id,
            project_id=project_id,
            name=name,
            service_type="api",
            criticality="tier_1",
            health_endpoint="/health",
        )
        db.add(svc)
        db.commit()
        db.refresh(svc)
        return svc

    @staticmethod
    def create_document(db: Session, workspace_id: str, title: str = "DR Runbook") -> Document:
        content = "Sample disaster recovery document content."
        doc = Document(
            workspace_id=workspace_id,
            title=title,
            filename="dr_runbook.md",
            file_type=".md",
            file_size_bytes=len(content),
            checksum_sha256=compute_sha256(content),
            status="indexed",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        return doc

    @staticmethod
    def create_incident(
        db: Session, workspace_id: str, project_id: str, title: str = "High Latency Incident"
    ) -> Incident:
        inc = Incident(
            workspace_id=workspace_id,
            project_id=project_id,
            title=title,
            severity="high",
            status="open",
            description="High latency on API endpoints",
            impact_summary="Service response times degraded",
            approval_status="pending_approval",
        )
        db.add(inc)
        db.commit()
        db.refresh(inc)
        return inc
