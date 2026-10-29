from sqlalchemy.orm import Session

from app.rag.ingestion import DocumentIngestionPipeline
from app.schemas.ingestion import IngestionResponse


class IngestionService:
    def __init__(self, db: Session):
        self.db = db
        self.pipeline = DocumentIngestionPipeline(db)

    def ingest_document(
        self,
        document_id: str,
        workspace_id: str,
        raw_content: bytes,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ) -> IngestionResponse:
        return self.pipeline.ingest_document(
            document_id=document_id,
            workspace_id=workspace_id,
            raw_content=raw_content,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

    def reindex_document(
        self,
        document_id: str,
        workspace_id: str,
    ) -> IngestionResponse:
        return self.pipeline.reindex_document_chunks(
            document_id=document_id,
            workspace_id=workspace_id,
        )
