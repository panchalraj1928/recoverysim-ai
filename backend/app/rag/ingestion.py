import time

from sqlalchemy.orm import Session

from app.db.repositories.chunks import ChunkRepository
from app.db.repositories.documents import DocumentRepository
from app.models.document_chunk import DocumentChunk
from app.rag.chunking import TextChunker
from app.rag.embeddings import EmbeddingService
from app.rag.metadata import MetadataBuilder
from app.rag.parsers import DocumentParser
from app.schemas.ingestion import IngestionResponse


class DocumentIngestionPipeline:
    """End-to-end ingestion pipeline parsing, chunking, embedding, and indexing documents."""

    def __init__(self, db: Session):
        self.db = db
        self.doc_repo = DocumentRepository(db)
        self.chunk_repo = ChunkRepository(db)
        self.embedding_service = EmbeddingService()

    def ingest_document(
        self,
        document_id: str,
        workspace_id: str,
        raw_content: bytes,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ) -> IngestionResponse:
        start_time = time.perf_counter()

        doc = self.doc_repo.get_by_id(document_id, workspace_id)
        if not doc:
            raise ValueError(f"Document {document_id} not found in workspace {workspace_id}")

        # 1. Parse text from bytes
        try:
            text = DocumentParser.parse_text(raw_content, doc.file_type)
        except Exception:
            doc.status = "failed"
            self.doc_repo.update(doc)
            raise

        try:
            # 2. Chunk text
            chunker = TextChunker(chunk_size=chunk_size, chunk_overlap=chunk_overlap)
            base_meta = MetadataBuilder.build_document_metadata(
                document_id=doc.id,
                workspace_id=workspace_id,
                title=doc.title,
                filename=doc.filename,
                file_type=doc.file_type,
            )
            raw_chunks = chunker.split_text(text, base_metadata=base_meta)

            # Remove old chunks if re-indexing
            self.chunk_repo.delete_by_document(doc.id, workspace_id)

            if not raw_chunks:
                doc.status = "indexed"
                doc.chunk_count = 0
                self.doc_repo.update(doc)
                return IngestionResponse(
                    document_id=doc.id,
                    status="indexed",
                    chunks_created=0,
                    total_tokens=0,
                    duration_ms=(time.perf_counter() - start_time) * 1000,
                    message="Document was empty; indexed 0 chunks.",
                )

            # 3. Generate embeddings in batch
            texts_to_embed = [c.content for c in raw_chunks]
            embeddings = self.embedding_service.generate_embeddings(texts_to_embed)

            # 4. Create DocumentChunk database records
            db_chunks = []
            total_tokens = 0
            for i, c in enumerate(raw_chunks):
                chunk_meta = MetadataBuilder.build_chunk_metadata(
                    document_id=doc.id,
                    chunk_index=c.index,
                    document_title=doc.title,
                )
                embedding_vector = embeddings[i] if i < len(embeddings) else None
                total_tokens += c.token_count

                db_chunk = DocumentChunk(
                    document_id=doc.id,
                    workspace_id=workspace_id,
                    chunk_index=c.index,
                    content=c.content,
                    token_count=c.token_count,
                    embedding=embedding_vector,
                    metadata_json=chunk_meta,
                )
                db_chunks.append(db_chunk)

            self.chunk_repo.create_many(db_chunks)

            # 5. Update document status
            doc.status = "indexed"
            doc.chunk_count = len(db_chunks)
            self.doc_repo.update(doc)
        except Exception:
            doc.status = "failed"
            self.doc_repo.update(doc)
            raise

        duration_ms = (time.perf_counter() - start_time) * 1000
        return IngestionResponse(
            document_id=doc.id,
            status="indexed",
            chunks_created=len(db_chunks),
            total_tokens=total_tokens,
            duration_ms=round(duration_ms, 2),
            message=f"Successfully indexed {len(db_chunks)} chunks.",
        )

    def reindex_document_chunks(
        self,
        document_id: str,
        workspace_id: str,
    ) -> IngestionResponse:
        """
        Safely re-embeds existing persisted DocumentChunk records in-place using the
        active EmbeddingService without deleting or resetting database records.
        """
        start_time = time.perf_counter()
        doc = self.doc_repo.get_by_id(document_id, workspace_id)
        if not doc:
            raise ValueError(f"Document {document_id} not found in workspace {workspace_id}")

        existing_chunks = self.chunk_repo.list_by_document(document_id, workspace_id)
        if not existing_chunks:
            return IngestionResponse(
                document_id=doc.id,
                status=doc.status,
                chunks_created=0,
                total_tokens=0,
                duration_ms=round((time.perf_counter() - start_time) * 1000, 2),
                message="No stored chunks found to re-index.",
            )

        texts_to_embed = [c.content for c in existing_chunks]
        embeddings = self.embedding_service.generate_embeddings(texts_to_embed)

        total_tokens = 0
        for i, chunk in enumerate(existing_chunks):
            chunk.embedding = embeddings[i]
            total_tokens += chunk.token_count

        doc.status = "indexed"
        doc.chunk_count = len(existing_chunks)
        self.db.commit()

        duration_ms = (time.perf_counter() - start_time) * 1000
        return IngestionResponse(
            document_id=doc.id,
            status="indexed",
            chunks_created=len(existing_chunks),
            total_tokens=total_tokens,
            duration_ms=round(duration_ms, 2),
            message=f"Successfully re-indexed {len(existing_chunks)} chunks in-place.",
        )
