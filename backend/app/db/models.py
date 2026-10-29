"""
Consolidated models registry ensuring all SQLAlchemy models are registered
with Base.metadata for Alembic autogeneration and table management.
"""

from app.db.base import Base
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.evaluation import Evaluation
from app.models.incident import Incident
from app.models.project import Project
from app.models.runbook import Runbook
from app.models.service import Service
from app.models.simulation import Simulation
from app.models.user import User
from app.models.workspace import Workspace

__all__ = [
    "Base",
    "User",
    "Workspace",
    "Project",
    "Service",
    "Document",
    "DocumentChunk",
    "Runbook",
    "Simulation",
    "Incident",
    "Evaluation",
    "AuditLog",
]
