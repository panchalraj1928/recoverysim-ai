from typing import Any

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict, Field
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session

from app.models.document_chunk import DocumentChunk
from app.rag.embeddings import EmbeddingService
from app.rag.vector_store import VectorStore

RESERVED_METADATA_KEYS = frozenset(
    {
        "chunk_id",
        "document_id",
        "chunk_index",
        "workspace_id",
        "token_count",
        "source_title",
    }
)


class DocumentChunkBridge:
    """Safe, typed bridge between DocumentChunk ORM models and LangChain Documents."""

    @classmethod
    def resolve_source_title(cls, chunk: DocumentChunk) -> str:
        """
        Resolves human-readable source title according to authoritative precedence:
        1. chunk.metadata_json["source_title"] (if non-empty string)
        2. chunk.metadata_json["title"] (if non-empty string)
        3. chunk.document.title (only if already loaded in memory, avoiding lazy SQL loading)
        4. "Document" (fallback default)
        """
        meta = chunk.metadata_json
        if isinstance(meta, dict):
            st = meta.get("source_title")
            if isinstance(st, str) and st.strip():
                return st.strip()
            t = meta.get("title")
            if isinstance(t, str) and t.strip():
                return t.strip()

        # Prevent implicit lazy SQL loading: only read if relationship is already loaded
        try:
            insp = sa_inspect(chunk)
            if insp is not None and "document" in insp.dict:
                doc = chunk.document
                if doc and isinstance(getattr(doc, "title", None), str) and doc.title.strip():
                    return doc.title.strip()
        except Exception:
            pass

        return "Document"

    @classmethod
    def to_document(cls, chunk: DocumentChunk, source_title: str | None = None) -> Document:
        """Converts an ORM DocumentChunk into a LangChain Document with pure primitive metadata."""
        resolved_title = source_title or cls.resolve_source_title(chunk)

        # Extract safe primitive custom metadata, omitting reserved keys and non-primitives
        user_meta: dict[str, Any] = {}
        if isinstance(chunk.metadata_json, dict):
            user_meta = {
                k: v
                for k, v in chunk.metadata_json.items()
                if k not in RESERVED_METADATA_KEYS and isinstance(v, (str, int, float, bool))
            }

        metadata: dict[str, Any] = {
            **user_meta,
            "chunk_id": str(chunk.id),
            "document_id": str(chunk.document_id),
            "chunk_index": int(chunk.chunk_index),
            "workspace_id": str(chunk.workspace_id),
            "token_count": int(chunk.token_count or 0),
            "source_title": resolved_title,
        }

        return Document(
            page_content=chunk.content,
            metadata=metadata,
        )

    @classmethod
    def build_chunk_map(cls, chunks: list[DocumentChunk]) -> dict[str, DocumentChunk]:
        """Constructs an in-memory lookup table keyed by chunk_id."""
        return {str(c.id): c for c in chunks}

    @classmethod
    def resolve_chunks_from_map(
        cls, documents: list[Document], chunk_map: dict[str, DocumentChunk]
    ) -> list[DocumentChunk]:
        """Resolves LangChain Documents back to original in-memory DocumentChunk objects."""
        resolved: list[DocumentChunk] = []
        for doc in documents:
            chunk_id = doc.metadata.get("chunk_id")
            if chunk_id and chunk_id in chunk_map:
                resolved.append(chunk_map[chunk_id])
        return resolved


class RecoverySimRetriever(BaseRetriever):
    """LangChain custom retriever adapter wrapping pgvector vector store and ChunkRepository."""

    workspace_id: str = Field(description="Multi-tenant workspace ID")
    top_k: int = Field(default=5, ge=1, le=50)
    threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    document_ids: list[str] | None = Field(default=None)
    db: Any = Field(default=None, description="SQLAlchemy Session")
    embedding_service: Any = Field(default=None)
    vector_store: Any = Field(default=None)

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="ignore")

    def _get_vector_store(self) -> VectorStore:
        if self.vector_store is not None:
            return self.vector_store
        if self.db is None:
            raise ValueError("RecoverySimRetriever requires either db or vector_store.")
        return VectorStore(self.db)

    def _get_embeddings(self) -> EmbeddingService:
        if self.embedding_service is not None:
            return self.embedding_service
        return EmbeddingService()

    def retrieve_chunks(self, query: str) -> list[DocumentChunk]:
        """Direct retrieval returning SQLAlchemy DocumentChunk ORM models."""
        if self.document_ids is not None and len(self.document_ids) == 0:
            return []

        embeddings = self._get_embeddings()
        vector_store = self._get_vector_store()
        query_vector = embeddings.generate_single_embedding(query)
        return vector_store.search_similar(
            workspace_id=self.workspace_id,
            embedding=query_vector,
            top_k=self.top_k,
            threshold=self.threshold,
            document_ids=self.document_ids,
        )

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun | None = None,
    ) -> list[Document]:
        """LangChain standard interface returning pure Documents with primitive metadata."""
        chunks = self.retrieve_chunks(query)
        return [DocumentChunkBridge.to_document(c) for c in chunks]


class Retriever:
    """Orchestrates query vectorization and similarity chunk retrieval."""

    def __init__(self, db: Session, embedding_service: EmbeddingService | None = None):
        self.db = db
        self.embeddings = embedding_service or EmbeddingService()
        self.vector_store = VectorStore(db)

    def retrieve(
        self,
        workspace_id: str,
        query: str,
        top_k: int = 5,
        threshold: float = 0.5,
        document_ids: list[str] | None = None,
    ) -> list[DocumentChunk]:
        """Preserves existing signature and return type (list[DocumentChunk])."""
        adapter = RecoverySimRetriever(
            workspace_id=workspace_id,
            top_k=top_k,
            threshold=threshold,
            document_ids=document_ids,
            db=self.db,
            embedding_service=self.embeddings,
            vector_store=self.vector_store,
        )
        return adapter.retrieve_chunks(query)
