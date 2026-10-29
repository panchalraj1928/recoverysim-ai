import json
from unittest.mock import MagicMock

from langchain_core.documents import Document
from sqlalchemy.orm import Session

from app.models.document import Document as DBDocument
from app.models.document_chunk import DocumentChunk
from app.models.workspace import Workspace
from app.rag.retriever import (
    RESERVED_METADATA_KEYS,
    DocumentChunkBridge,
    RecoverySimRetriever,
    Retriever,
)


def _create_test_document_and_chunks(
    db: Session,
    workspace_id: str,
    title: str = "Test Operational Runbook",
    num_chunks: int = 2,
    base_metadata: dict | None = None,
) -> tuple[DBDocument, list[DocumentChunk]]:
    doc = DBDocument(
        workspace_id=workspace_id,
        title=title,
        filename=f"{title.lower().replace(' ', '_')}.txt",
        file_type=".txt",
        file_size_bytes=1000,
        checksum_sha256=f"hash_{title}",
        status="indexed",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    chunks = []
    for i in range(num_chunks):
        meta = dict(base_metadata or {})
        meta["source_title"] = title
        chunk = DocumentChunk(
            document_id=doc.id,
            workspace_id=workspace_id,
            chunk_index=i,
            content=f"Content for chunk {i} of {title}. System recovery procedure details.",
            token_count=15,
            metadata_json=meta,
        )
        chunks.append(chunk)

    db.add_all(chunks)
    db.commit()
    for c in chunks:
        db.refresh(c)

    return doc, chunks


def test_recovery_sim_retriever_invoke_returns_langchain_documents_with_primitive_metadata(
    db_session: Session, test_workspace: Workspace
):
    """
    Verifies that RecoverySimRetriever.invoke(query) returns list[Document],
    where every metadata entry is a JSON-serializable primitive and NO ORM objects exist.
    """
    doc, chunks = _create_test_document_and_chunks(
        db_session, test_workspace.id, "Database Failover Guide"
    )

    # Mock embedding service to avoid network calls
    mock_embeddings = MagicMock()
    mock_embeddings.generate_single_embedding.return_value = [0.1] * 1536

    retriever = RecoverySimRetriever(
        workspace_id=test_workspace.id,
        top_k=5,
        threshold=0.5,
        db=db_session,
        embedding_service=mock_embeddings,
    )

    documents = retriever.invoke("failover database")

    assert isinstance(documents, list)
    assert len(documents) == 2
    for doc_item in documents:
        # 1. Exact LangChain Document type
        assert isinstance(doc_item, Document)
        assert type(doc_item) is Document
        assert isinstance(doc_item.page_content, str)
        assert isinstance(doc_item.metadata, dict)

        # 2. Contains authoritative keys
        assert "chunk_id" in doc_item.metadata
        assert "document_id" in doc_item.metadata
        assert "chunk_index" in doc_item.metadata
        assert "workspace_id" in doc_item.metadata
        assert "token_count" in doc_item.metadata
        assert "source_title" in doc_item.metadata

        # 3. No SQLAlchemy ORM instances inside metadata
        for k, v in doc_item.metadata.items():
            assert not isinstance(v, DocumentChunk), (
                f"Metadata key {k} must not contain DocumentChunk!"
            )
            assert isinstance(v, (str, int, float, bool)), (
                f"Metadata value for {k} must be primitive, got {type(v)}"
            )

        # 4. Strictly JSON-serializable
        serialized = json.dumps(doc_item.metadata)
        assert isinstance(serialized, str)


def test_legacy_retriever_retrieve_returns_document_chunks(
    db_session: Session, test_workspace: Workspace
):
    """
    Verifies backward compatibility: Retriever.retrieve() continues to return
    list[DocumentChunk] for existing pipeline consumers.
    """
    doc, chunks = _create_test_document_and_chunks(db_session, test_workspace.id, "Legacy Runbook")

    mock_embeddings = MagicMock()
    mock_embeddings.generate_single_embedding.return_value = [0.1] * 1536

    legacy_retriever = Retriever(db=db_session, embedding_service=mock_embeddings)
    results = legacy_retriever.retrieve(workspace_id=test_workspace.id, query="runbook steps")

    assert isinstance(results, list)
    assert len(results) == 2
    for chunk_item in results:
        assert isinstance(chunk_item, DocumentChunk)
        assert type(chunk_item) is DocumentChunk
        assert hasattr(chunk_item, "content")
        assert hasattr(chunk_item, "document_id")
        assert hasattr(chunk_item, "chunk_index")
        assert chunk_item.document_id == doc.id


def test_reserved_metadata_keys_overwrite_protection(
    db_session: Session, test_workspace: Workspace
):
    """
    Verifies that chunk.metadata_json cannot spoof or overwrite authoritative fields
    (document_id, chunk_index, chunk_id, workspace_id, token_count).
    """
    spoofed_meta = {
        "document_id": "malicious_doc_id",
        "workspace_id": "malicious_workspace_id",
        "chunk_index": 9999,
        "chunk_id": "malicious_chunk_id",
        "token_count": 0,
        "valid_custom_field": "operational_verified",
    }

    doc = DBDocument(
        workspace_id=test_workspace.id,
        title="Tampered Document",
        filename="tampered.txt",
        file_type=".txt",
        file_size_bytes=500,
        checksum_sha256="hash_tampered",
        status="indexed",
    )
    db_session.add(doc)
    db_session.commit()
    db_session.refresh(doc)

    chunk = DocumentChunk(
        document_id=doc.id,
        workspace_id=test_workspace.id,
        chunk_index=0,
        content="Tamper testing chunk content.",
        token_count=12,
        metadata_json=spoofed_meta,
    )
    db_session.add(chunk)
    db_session.commit()
    db_session.refresh(chunk)

    langchain_doc = DocumentChunkBridge.to_document(chunk)

    # Verify reserved keys set
    assert "document_id" in RESERVED_METADATA_KEYS
    assert "workspace_id" in RESERVED_METADATA_KEYS
    assert "chunk_index" in RESERVED_METADATA_KEYS
    assert "chunk_id" in RESERVED_METADATA_KEYS
    assert "token_count" in RESERVED_METADATA_KEYS
    assert "source_title" in RESERVED_METADATA_KEYS

    # Authoritative fields must match database columns, NOT spoofed values
    assert langchain_doc.metadata["document_id"] == doc.id
    assert langchain_doc.metadata["workspace_id"] == test_workspace.id
    assert langchain_doc.metadata["chunk_index"] == 0
    assert langchain_doc.metadata["chunk_id"] == chunk.id
    assert langchain_doc.metadata["token_count"] == 12

    # Safe user field is preserved
    assert langchain_doc.metadata["valid_custom_field"] == "operational_verified"


def test_source_title_resolution_hierarchy(db_session: Session, test_workspace: Workspace):
    """
    Verifies the authoritative source_title fallback hierarchy:
    1. metadata_json.source_title
    2. metadata_json.title
    3. loaded document relationship title (without lazy loading)
    4. "Document"
    """
    doc, _ = _create_test_document_and_chunks(
        db_session, test_workspace.id, "Parent Doc Title", num_chunks=0
    )

    # 1. Explicit source_title wins
    c1 = DocumentChunk(
        document_id=doc.id,
        workspace_id=test_workspace.id,
        chunk_index=0,
        content="C1",
        metadata_json={"source_title": "Primary Source Title", "title": "Secondary Title"},
    )
    assert DocumentChunkBridge.resolve_source_title(c1) == "Primary Source Title"

    # 2. Fallback to title when source_title is missing
    c2 = DocumentChunk(
        document_id=doc.id,
        workspace_id=test_workspace.id,
        chunk_index=1,
        content="C2",
        metadata_json={"title": "Secondary Title Only"},
    )
    assert DocumentChunkBridge.resolve_source_title(c2) == "Secondary Title Only"

    # 3. Fallback when title is blank or whitespace
    c3 = DocumentChunk(
        document_id=doc.id,
        workspace_id=test_workspace.id,
        chunk_index=2,
        content="C3",
        metadata_json={"source_title": "   ", "title": ""},
    )
    assert DocumentChunkBridge.resolve_source_title(c3) == "Document"

    # 4. Fallback when metadata_json is None
    c4 = DocumentChunk(
        document_id=doc.id,
        workspace_id=test_workspace.id,
        chunk_index=3,
        content="C4",
        metadata_json=None,
    )
    assert DocumentChunkBridge.resolve_source_title(c4) == "Document"


def test_document_ids_filtering_semantics(db_session: Session, test_workspace: Workspace):
    """
    Verifies document_ids filtering contract:
    - None: unfiltered (returns chunks from all documents)
    - []: empty list returns [] immediately (zero results, does not broaden search)
    - [doc_id]: filters before top_k
    """
    doc1, chunks1 = _create_test_document_and_chunks(
        db_session, test_workspace.id, "Doc 1", num_chunks=2
    )
    doc2, chunks2 = _create_test_document_and_chunks(
        db_session, test_workspace.id, "Doc 2", num_chunks=2
    )

    mock_embeddings = MagicMock()
    mock_embeddings.generate_single_embedding.return_value = [0.1] * 1536

    # 1. document_ids=None -> returns all documents (up to top_k)
    retriever_all = RecoverySimRetriever(
        workspace_id=test_workspace.id,
        top_k=10,
        document_ids=None,
        db=db_session,
        embedding_service=mock_embeddings,
    )
    all_results = retriever_all.retrieve_chunks("test")
    assert len(all_results) == 4

    # 2. document_ids=[] -> MUST return 0 results (never broadens to all docs)
    retriever_empty = RecoverySimRetriever(
        workspace_id=test_workspace.id,
        top_k=10,
        document_ids=[],
        db=db_session,
        embedding_service=mock_embeddings,
    )
    empty_results = retriever_empty.retrieve_chunks("test")
    assert empty_results == []

    # 3. document_ids=[doc1.id] -> returns only chunks from doc1
    retriever_filtered = RecoverySimRetriever(
        workspace_id=test_workspace.id,
        top_k=10,
        document_ids=[doc1.id],
        db=db_session,
        embedding_service=mock_embeddings,
    )
    filtered_results = retriever_filtered.retrieve_chunks("test")
    assert len(filtered_results) == 2
    assert all(c.document_id == doc1.id for c in filtered_results)


def test_document_chunk_bridge_bidirectional_operations(
    db_session: Session, test_workspace: Workspace
):
    """
    Verifies DocumentChunkBridge methods:
    to_document, build_chunk_map, and resolve_chunks_from_map.
    """
    doc, chunks = _create_test_document_and_chunks(
        db_session, test_workspace.id, "Bridge Test Doc", num_chunks=3
    )

    # 1. Convert chunks to documents
    docs = [DocumentChunkBridge.to_document(c) for c in chunks]
    assert len(docs) == 3

    # 2. Build chunk map
    chunk_map = DocumentChunkBridge.build_chunk_map(chunks)
    assert len(chunk_map) == 3
    for c in chunks:
        assert c.id in chunk_map
        assert chunk_map[c.id] is c

    # 3. Resolve back from documents
    resolved = DocumentChunkBridge.resolve_chunks_from_map(docs, chunk_map)
    assert len(resolved) == 3
    assert resolved == chunks
