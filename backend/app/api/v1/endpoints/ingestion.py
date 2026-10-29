from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.db.session import get_db
from app.dependencies import get_current_workspace_id, require_role
from app.models.user import User
from app.schemas.ingestion import IngestionRequest, IngestionResponse
from app.services.audit_service import AuditService
from app.services.document_service import DocumentService
from app.services.ingestion_service import IngestionService

router = APIRouter()


@router.post("/reindex", response_model=IngestionResponse, tags=["Ingestion"])
def trigger_reindex(
    request: IngestionRequest,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> IngestionResponse:
    """Safely re-embeds existing persisted chunks of a document in-place without overwriting text."""
    doc_service = DocumentService(db)
    doc = doc_service.get_document(request.document_id, workspace_id)

    ingest_service = IngestionService(db)
    response = ingest_service.reindex_document(
        document_id=doc.id,
        workspace_id=workspace_id,
    )
    AuditService(db).log_action(
        workspace_id=workspace_id,
        action="document.reindexed",
        resource_type="document",
        resource_id=doc.id,
        user_id=current_user.id,
        details={
            "chunks_reindexed": response.chunks_created,
            "total_tokens": response.total_tokens,
        },
    )
    return response
