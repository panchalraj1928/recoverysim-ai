from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import EmbeddingDimensionMismatchError
from app.models.document_chunk import DocumentChunk


class ChunkRepository:
    def __init__(self, db: Session):
        self.db = db

    def create_many(self, chunks: list[DocumentChunk]) -> list[DocumentChunk]:
        for chunk in chunks:
            if chunk.embedding is not None and isinstance(chunk.embedding, list):
                if len(chunk.embedding) != settings.EMBEDDING_DIMENSIONS:
                    raise EmbeddingDimensionMismatchError(
                        actual_dim=len(chunk.embedding),
                        expected_dim=settings.EMBEDDING_DIMENSIONS,
                    )
        self.db.add_all(chunks)
        self.db.commit()
        for chunk in chunks:
            self.db.refresh(chunk)
        return chunks

    def list_by_document(self, document_id: str, workspace_id: str) -> list[DocumentChunk]:
        return (
            self.db.query(DocumentChunk)
            .filter(
                DocumentChunk.document_id == document_id, DocumentChunk.workspace_id == workspace_id
            )
            .order_by(DocumentChunk.chunk_index.asc())
            .all()
        )

    def delete_by_document(self, document_id: str, workspace_id: str) -> int:
        count = (
            self.db.query(DocumentChunk)
            .filter(
                DocumentChunk.document_id == document_id, DocumentChunk.workspace_id == workspace_id
            )
            .delete(synchronize_session=False)
        )
        self.db.commit()
        return count

    def search_similar(
        self,
        workspace_id: str,
        embedding: list[float],
        top_k: int = 5,
        threshold: float = 0.5,
        document_ids: list[str] | None = None,
    ) -> list[DocumentChunk]:
        """
        Retrieves top_k chunks matching the query embedding within the given workspace.

        DIALECT BEHAVIOR & LIMITATIONS:
        - PostgreSQL + pgvector:
            Executes cosine distance calculation (<=>), applies similarity threshold
            filtering (1.0 - threshold) when threshold > 0.0, orders by distance ascending,
            and applies top_k. If document_ids is provided, applies SQL pre-filtering before
            distance sort and limit.
        - SQLite (Local Unit Tests):
            SQLite stores embeddings as JSON text and lacks native vector math functions.
            Therefore, SQLite does NOT support cosine similarity calculation or distance thresholding.
            SQLite enforces workspace_id isolation, document_ids pre-filtering, and top_k limits,
            falling back to deterministic chunk_index.asc() ordering.
        - document_ids semantics:
            - None: Unfiltered workspace retrieval.
            - []: Empty list short-circuits immediately to return [] without database query.
            - list[str]: Filtered at the SQL level before ordering and limit.
        """
        if document_ids is not None and len(document_ids) == 0:
            return []

        if embedding is not None:
            if not isinstance(embedding, list) or len(embedding) != settings.EMBEDDING_DIMENSIONS:
                actual_dim = len(embedding) if isinstance(embedding, list) else 0
                raise EmbeddingDimensionMismatchError(
                    actual_dim=actual_dim,
                    expected_dim=settings.EMBEDDING_DIMENSIONS,
                )

        dialect_name = self.db.bind.dialect.name if self.db.bind else "sqlite"
        if dialect_name == "postgresql":
            # Using pgvector cosine distance operator <=>
            query = self.db.query(DocumentChunk).filter(
                DocumentChunk.workspace_id == workspace_id,
                DocumentChunk.embedding.isnot(None),
            )
            if document_ids:
                query = query.filter(DocumentChunk.document_id.in_(document_ids))
            if threshold is not None and threshold > 0.0:
                max_distance = max(0.0, 1.0 - float(threshold))
                query = query.filter(
                    DocumentChunk.embedding.cosine_distance(embedding) <= max_distance
                )

            stmt = query.order_by(DocumentChunk.embedding.cosine_distance(embedding)).limit(top_k)
            return stmt.all()
        else:
            # Fallback for SQLite / unit testing without pgvector
            query = self.db.query(DocumentChunk).filter(DocumentChunk.workspace_id == workspace_id)
            if document_ids:
                query = query.filter(DocumentChunk.document_id.in_(document_ids))
            return query.order_by(DocumentChunk.chunk_index.asc()).limit(top_k).all()
