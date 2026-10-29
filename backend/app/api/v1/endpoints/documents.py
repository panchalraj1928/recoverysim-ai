from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import UserRole
from app.core.exceptions import DocumentProcessingError, RecoverySimException
from app.core.rate_limit import rate_limiter
from app.db.session import get_db
from app.dependencies import get_current_workspace_id, require_role
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.document import DocumentCreate, DocumentDetailResponse, DocumentResponse
from app.services.audit_service import AuditService
from app.services.document_service import DocumentService
from app.services.ingestion_service import IngestionService
from app.utils.file_validation import (
    read_bounded_file,
    sanitize_filename,
    validate_file_extension,
)
from app.utils.hashing import compute_sha256

router = APIRouter()


@router.get("/", response_model=list[DocumentResponse], tags=["Documents"])
def list_documents(
    skip: int = 0,
    limit: int = 100,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> list[DocumentResponse]:
    """Lists operational documents uploaded to the workspace."""
    service = DocumentService(db)
    docs = service.list_documents(workspace_id=workspace_id, skip=skip, limit=limit)
    return [DocumentResponse.model_validate(d) for d in docs]


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Documents"],
)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(...),
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """Uploads, validates, hashes, and indexes an operational document or runbook."""
    # 0. Enforce workspace upload rate limit (abuse protection)
    rate_limiter.check_rate_limit(
        key=f"upload:{workspace_id}",
        max_requests=settings.UPLOAD_RATE_LIMIT_PER_MINUTE,
        window_seconds=60,
    )

    # 1. Validate filename and extension BEFORE reading file body
    clean_filename = sanitize_filename(file.filename or "uploaded_file")
    ext = validate_file_extension(clean_filename)

    # 2. Read file in bounded chunks enforcing maximum size limit
    content = await read_bounded_file(file)
    checksum = compute_sha256(content)

    doc_service = DocumentService(db)
    doc_create = DocumentCreate(
        title=title,
        filename=clean_filename,
        file_type=ext,
        file_size_bytes=len(content),
        checksum_sha256=checksum,
    )
    doc = doc_service.create_document(workspace_id=workspace_id, data=doc_create)

    # Trigger ingestion
    ingest_service = IngestionService(db)
    try:
        ingest_service.ingest_document(
            document_id=doc.id,
            workspace_id=workspace_id,
            raw_content=content,
        )
    except RecoverySimException:
        raise
    except Exception as exc:
        raise DocumentProcessingError(
            f"Document ingestion failed: {str(exc)}",
            details={"document_id": doc.id, "error": str(exc)},
        ) from exc

    refreshed_doc = doc_service.get_document(doc.id, workspace_id)
    AuditService(db).log_action(
        workspace_id=workspace_id,
        action="document.uploaded",
        resource_type="document",
        resource_id=refreshed_doc.id,
        user_id=current_user.id,
        details={
            "title": refreshed_doc.title,
            "filename": refreshed_doc.filename,
            "file_type": refreshed_doc.file_type,
            "chunk_count": refreshed_doc.chunk_count,
        },
    )
    return DocumentResponse.model_validate(refreshed_doc)


@router.get("/{document_id}", response_model=DocumentDetailResponse, tags=["Documents"])
def get_document(
    document_id: str,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> DocumentDetailResponse:
    """Retrieves document metadata and indexed chunks."""
    service = DocumentService(db)
    doc = service.get_document(document_id=document_id, workspace_id=workspace_id)
    chunks = service.chunk_repo.list_by_document(document_id=document_id, workspace_id=workspace_id)
    doc_dict = DocumentResponse.model_validate(doc).model_dump()
    doc_dict["chunks"] = [
        {
            "id": c.id,
            "chunk_index": c.chunk_index,
            "content": c.content,
            "token_count": c.token_count,
            "metadata_json": c.metadata_json,
        }
        for c in chunks
    ]
    return DocumentDetailResponse(**doc_dict)


@router.delete("/{document_id}", response_model=MessageResponse, tags=["Documents"])
def delete_document(
    document_id: str,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Deletes a document and all indexed vector chunks from the workspace."""
    service = DocumentService(db)
    service.delete_document(document_id=document_id, workspace_id=workspace_id)
    AuditService(db).log_action(
        workspace_id=workspace_id,
        action="document.deleted",
        resource_type="document",
        resource_id=document_id,
        user_id=current_user.id,
    )
    return MessageResponse(message=f"Document '{document_id}' deleted successfully.")
