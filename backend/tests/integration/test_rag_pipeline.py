from typing import Any

import pytest
from langchain_core.language_models.chat_models import SimpleChatModel
from langchain_core.messages import BaseMessage
from sqlalchemy.orm import Session

from app.core.exceptions import DocumentProcessingError, RecoverySimException
from app.models.document import Document
from app.models.workspace import Workspace
from app.rag.generator import AnswerGenerator
from app.rag.ingestion import DocumentIngestionPipeline
from app.rag.pipeline import RAGPipeline
from app.schemas.knowledge import KnowledgeQueryRequest
from app.utils.hashing import compute_sha256


class EmptyResponseChatModel(SimpleChatModel):
    @property
    def _llm_type(self) -> str:
        return "empty-response-chat"

    def _call(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> str:
        return ""


class FailingChatModel(SimpleChatModel):
    @property
    def _llm_type(self) -> str:
        return "failing-chat"

    def _call(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> str:
        raise RecoverySimException(
            message="LLM provider rate limit exceeded.",
            code="LLM_RATE_LIMIT",
            status_code=429,
        )


def _ingest_test_doc(
    db: Session,
    workspace_id: str,
    title: str,
    filename: str,
    content: str,
) -> Document:
    doc = Document(
        workspace_id=workspace_id,
        title=title,
        filename=filename,
        file_type=".md",
        file_size_bytes=len(content),
        checksum_sha256=compute_sha256(content),
        status="pending",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    pipeline = DocumentIngestionPipeline(db)
    res = pipeline.ingest_document(
        document_id=doc.id,
        workspace_id=workspace_id,
        raw_content=content.encode("utf-8"),
        chunk_size=200,
        chunk_overlap=20,
    )
    assert res.chunks_created > 0
    assert res.status == "indexed"
    return doc


def test_rag_pipeline_end_to_end(db_session: Session):
    ws = Workspace(name="RAG Test WS", slug="rag-ws")
    db_session.add(ws)
    db_session.commit()

    content = (
        "# Database Failover Runbook\n\n"
        "When the primary database becomes unresponsive:\n"
        "1. Check replica lag.\n"
        "2. Promote the standby read-replica to primary.\n"
        "3. Update application connection pool endpoints."
    )
    doc = _ingest_test_doc(db_session, ws.id, "DB Runbook", "db_runbook.md", content)

    rag = RAGPipeline(db_session)
    resp = rag.query(
        workspace_id=ws.id,
        request=KnowledgeQueryRequest(query="How to failover unresponsive database?"),
    )

    assert resp.grounded is True
    assert len(resp.citations) > 0
    assert resp.citations[0].document_id == doc.id


def test_rag_pipeline_citations_match_retrieved_source_chunks_not_invented(db_session: Session):
    ws = Workspace(name="Citation Integrity WS", slug="cit-integrity-ws")
    db_session.add(ws)
    db_session.commit()

    doc_db = _ingest_test_doc(
        db_session,
        ws.id,
        "PostgreSQL High Availability",
        "pg_ha.md",
        "Step 1: Check pg_stat_replication. Step 2: Promote replica with pg_ctl promote.",
    )
    doc_redis = _ingest_test_doc(
        db_session,
        ws.id,
        "Redis Sentinel Guide",
        "redis_ha.md",
        "Configure sentinel monitor mymaster with quorum 2 for automatic sentinel failover.",
    )

    rag = RAGPipeline(db_session)
    resp = rag.query(
        workspace_id=ws.id,
        request=KnowledgeQueryRequest(
            query="How to execute PostgreSQL failover using pg_ctl promote?",
            top_k=2,
        ),
    )

    assert resp.grounded is True
    assert len(resp.citations) > 0

    valid_doc_ids = {doc_db.id, doc_redis.id}
    for citation in resp.citations:
        # Citations must NEVER contain invented/hallucinated document IDs
        assert citation.document_id in valid_doc_ids
        assert isinstance(citation.chunk_index, int)
        assert citation.document_title in ("PostgreSQL High Availability", "Redis Sentinel Guide")


def test_rag_pipeline_workspace_isolation_enforced(db_session: Session):
    ws_a = Workspace(name="Workspace A Public", slug="ws-a-pub")
    ws_b = Workspace(name="Workspace B Secret", slug="ws-b-sec")
    db_session.add_all([ws_a, ws_b])
    db_session.commit()

    # Secret document ingested only into Workspace B
    _ingest_test_doc(
        db_session,
        ws_b.id,
        "Super Secret API Token Guide",
        "secret_tokens.md",
        "Authentication keys for AWS root account: AKIAIOSFODNN7EXAMPLE. Keep strictly confidential.",
    )

    rag = RAGPipeline(db_session)
    # Query in Workspace A with exact matching keywords from Workspace B's document
    resp = rag.query(
        workspace_id=ws_a.id,
        request=KnowledgeQueryRequest(
            query="What are the authentication keys for AWS root account?"
        ),
    )

    # Must find ZERO chunks from Workspace B
    assert resp.grounded is False
    assert resp.missing_evidence is True
    assert resp.citations == []
    assert "Insufficient operational evidence" in resp.answer


def test_rag_pipeline_document_ids_filtering(db_session: Session):
    ws = Workspace(name="Doc Filter WS", slug="doc-filter-ws")
    db_session.add(ws)
    db_session.commit()

    doc_a = _ingest_test_doc(
        db_session,
        ws.id,
        "Kubernetes Ingress Runbook",
        "k8s_ingress.md",
        "Configure NGINX ingress controller with annotations for TLS termination.",
    )
    _ingest_test_doc(
        db_session,
        ws.id,
        "Storage NFS Runbook",
        "nfs_storage.md",
        "Mount NFS export volume at /mnt/data with options no_root_squash.",
    )

    rag = RAGPipeline(db_session)

    # 1. Filter explicitly to doc_a: citations must only come from doc_a
    resp_filtered = rag.query(
        workspace_id=ws.id,
        request=KnowledgeQueryRequest(
            query="How to configure ingress TLS?",
            document_ids=[doc_a.id],
        ),
    )
    assert resp_filtered.grounded is True
    assert all(c.document_id == doc_a.id for c in resp_filtered.citations)

    # 2. Empty document_ids list: must return zero results
    resp_empty_docs = rag.query(
        workspace_id=ws.id,
        request=KnowledgeQueryRequest(
            query="How to configure ingress TLS?",
            document_ids=[],
        ),
    )
    assert resp_empty_docs.grounded is False
    assert resp_empty_docs.missing_evidence is True
    assert resp_empty_docs.citations == []


def test_rag_pipeline_empty_retrieval_contract(db_session: Session):
    ws = Workspace(name="Empty Workspace", slug="empty-ws")
    db_session.add(ws)
    db_session.commit()

    rag = RAGPipeline(db_session)
    resp = rag.query(
        workspace_id=ws.id,
        request=KnowledgeQueryRequest(query="How to restart microservice cluster?"),
    )

    assert "Insufficient operational evidence" in resp.answer
    assert resp.citations == []
    assert resp.grounded is False
    assert resp.missing_evidence is True


def test_rag_pipeline_empty_model_output_behavior(db_session: Session):
    ws = Workspace(name="Empty Output WS", slug="empty-out-ws")
    db_session.add(ws)
    db_session.commit()

    _ingest_test_doc(
        db_session,
        ws.id,
        "DNS Failover Runbook",
        "dns_failover.md",
        "Route53 weighted routing policy with health check status probes.",
    )

    # RAG pipeline with generator using EmptyResponseChatModel
    generator = AnswerGenerator(chat_model=EmptyResponseChatModel())
    rag = RAGPipeline(db_session, generator=generator)

    resp = rag.query(
        workspace_id=ws.id,
        request=KnowledgeQueryRequest(query="Route53 DNS failover configuration?"),
    )

    assert resp.answer == ""
    assert resp.missing_evidence is True
    assert resp.grounded is False
    assert resp.citations == []


def test_rag_pipeline_provider_error_propagation(db_session: Session):
    ws = Workspace(name="Provider Error WS", slug="prov-err-ws")
    db_session.add(ws)
    db_session.commit()

    _ingest_test_doc(
        db_session,
        ws.id,
        "Kafka Cluster Runbook",
        "kafka.md",
        "Rebalance partition replicas when broker goes offline.",
    )

    generator = AnswerGenerator(chat_model=FailingChatModel())
    rag = RAGPipeline(db_session, generator=generator)

    with pytest.raises(RecoverySimException) as exc_info:
        rag.query(
            workspace_id=ws.id,
            request=KnowledgeQueryRequest(query="Kafka partition rebalancing?"),
        )

    assert exc_info.value.code == "LLM_RATE_LIMIT"
    assert exc_info.value.status_code == 429


def test_rag_pipeline_malformed_document_ingestion(db_session: Session):
    ws = Workspace(name="Malformed Doc WS", slug="malformed-ws")
    db_session.add(ws)
    db_session.commit()

    doc = Document(
        workspace_id=ws.id,
        title="Corrupted PDF Runbook",
        filename="corrupted.pdf",
        file_type=".pdf",
        file_size_bytes=14,
        checksum_sha256="fake_sha256_corrupt",
        status="pending",
    )
    db_session.add(doc)
    db_session.commit()
    db_session.refresh(doc)

    pipeline = DocumentIngestionPipeline(db_session)

    with pytest.raises(DocumentProcessingError) as exc_info:
        pipeline.ingest_document(
            document_id=doc.id,
            workspace_id=ws.id,
            raw_content=b"not a valid pdf header",
        )

    assert exc_info.value.code == "DOCUMENT_PROCESSING_FAILED"
    assert exc_info.value.status_code == 422

    db_session.refresh(doc)
    assert doc.status == "failed"


def test_rag_pipeline_accurate_model_metadata_serialization(db_session: Session):
    """
    REGRESSION TEST:
    Verifies that when LLM_PROVIDER='local', the RAG pipeline serializes model='local'
    in KnowledgeQueryResponse rather than hardcoding 'gpt-4o-mini'.
    """
    from app.llm.adapters import LocalChatModelAdapter
    from app.llm.local_provider import LocalLLMProvider

    ws = Workspace(name="Model Meta WS", slug="model-meta-ws")
    db_session.add(ws)
    db_session.commit()

    _ingest_test_doc(
        db_session,
        ws.id,
        "DNS Failover Runbook",
        "dns.md",
        "Point route53 latency record to secondary region.",
    )

    # 1. Using LocalChatModelAdapter
    local_generator = AnswerGenerator(chat_model=LocalChatModelAdapter())
    assert local_generator.model_name == "local"

    rag_local = RAGPipeline(db_session, generator=local_generator)
    resp = rag_local.query(
        workspace_id=ws.id,
        request=KnowledgeQueryRequest(query="How to perform DNS failover?"),
    )
    assert resp.model == "local"

    # 2. Using legacy LocalLLMProvider
    legacy_generator = AnswerGenerator(provider=LocalLLMProvider())
    assert legacy_generator.model_name == "local"

    rag_legacy = RAGPipeline(db_session, generator=legacy_generator)
    resp_legacy = rag_legacy.query(
        workspace_id=ws.id,
        request=KnowledgeQueryRequest(query="How to perform DNS failover?"),
    )
    assert resp_legacy.model == "local"
