from sqlalchemy.orm import Session

from app.db.repositories.chunks import ChunkRepository
from app.models.document_chunk import DocumentChunk


class VectorStore:
    """Provides vector storage and pgvector similarity retrieval interfaces."""

    def __init__(self, db: Session):
        self.repo = ChunkRepository(db)

    def store_chunks(self, chunks: list[DocumentChunk]) -> list[DocumentChunk]:
        return self.repo.create_many(chunks)

    def search_similar(
        self,
        workspace_id: str,
        embedding: list[float],
        top_k: int = 5,
        threshold: float = 0.5,
        document_ids: list[str] | None = None,
    ) -> list[DocumentChunk]:
        return self.repo.search_similar(
            workspace_id=workspace_id,
            embedding=embedding,
            top_k=top_k,
            threshold=threshold,
            document_ids=document_ids,
        )
