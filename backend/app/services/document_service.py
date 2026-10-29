from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError
from app.db.repositories.chunks import ChunkRepository
from app.db.repositories.documents import DocumentRepository
from app.models.document import Document
from app.schemas.document import DocumentCreate


class DocumentService:
    def __init__(self, db: Session):
        self.repo = DocumentRepository(db)
        self.chunk_repo = ChunkRepository(db)

    def get_document(self, document_id: str, workspace_id: str) -> Document:
        doc = self.repo.get_by_id(document_id, workspace_id)
        if not doc:
            raise ResourceNotFoundError("Document", document_id)
        return doc

    def list_documents(self, workspace_id: str, skip: int = 0, limit: int = 100) -> list[Document]:
        return self.repo.list_by_workspace(workspace_id, skip=skip, limit=limit)

    def get_document_by_checksum(self, checksum: str, workspace_id: str) -> Document | None:
        return self.repo.get_by_checksum(checksum, workspace_id)

    def create_document(self, workspace_id: str, data: DocumentCreate) -> Document:
        doc = Document(
            workspace_id=workspace_id,
            title=data.title,
            filename=data.filename,
            file_type=data.file_type,
            file_size_bytes=data.file_size_bytes,
            checksum_sha256=data.checksum_sha256,
            status="pending",
            metadata_json=data.metadata_json or {},
        )
        return self.repo.create(doc)

    def delete_document(self, document_id: str, workspace_id: str) -> None:
        doc = self.get_document(document_id, workspace_id)
        self.chunk_repo.delete_by_document(document_id, workspace_id)
        self.repo.delete(doc)
