import httpx
import pytest

from app.core.config import settings
from app.llm.gemini_provider import GeminiProvider
from app.llm.local_provider import LocalLLMProvider
from app.llm.openai_provider import OpenAIProvider
from app.models.document_chunk import DocumentChunk


def test_openai_embedding_model_and_dimensions():
    """
    Verifies that OpenAI provider targets 'text-embedding-3-small'
    and matches configured 1536 pgvector dimensions.
    """
    provider = OpenAIProvider(api_key="sk-test-key")
    assert provider.embedding_model == "text-embedding-3-small"
    assert settings.EMBEDDING_DIMENSIONS == 1536

    # Mock OpenAI embeddings response returning 1536-dimensional vector
    def mock_openai(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://api.openai.com/v1/embeddings"
        return httpx.Response(
            200,
            json={"data": [{"embedding": [0.01] * 1536, "index": 0}]},
        )

    # Monkeypatch httpx.Client to use mock transport
    original_client = httpx.Client
    try:
        httpx.Client = lambda **kwargs: original_client(
            transport=httpx.MockTransport(mock_openai), **kwargs
        )
        vectors = provider.embed(["sample operational text"])
        assert len(vectors) == 1
        assert len(vectors[0]) == 1536
        assert len(vectors[0]) == settings.EMBEDDING_DIMENSIONS
    finally:
        httpx.Client = original_client


def test_local_provider_embedding_dimensions():
    """
    Verifies that LocalLLMProvider outputs deterministic embeddings matching
    configured EMBEDDING_DIMENSIONS (1536).
    """
    provider = LocalLLMProvider(dimension=settings.EMBEDDING_DIMENSIONS)
    vectors = provider.embed(["primary database failover runbook"])
    assert len(vectors) == 1
    assert len(vectors[0]) == 1536
    assert provider.dimension == 1536


def test_gemini_embedding_model_returns_768_dimensions():
    """
    Verifies that Gemini's configured embedding model ('text-embedding-004')
    returns 768 dimensions in accordance with Google's API specification,
    which is INCOMPATIBLE with the PostgreSQL schema's vector(1536).
    """
    provider = GeminiProvider(api_key="AIzaSy-test-gemini-key")

    def mock_gemini(request: httpx.Request) -> httpx.Response:
        assert "text-embedding-004:batchEmbedContents" in str(request.url)
        # Google text-embedding-004 natively outputs 768 dimensions
        return httpx.Response(
            200,
            json={"embeddings": [{"values": [0.02] * 768}]},
        )

    original_client = httpx.Client
    try:
        httpx.Client = lambda **kwargs: original_client(
            transport=httpx.MockTransport(mock_gemini), **kwargs
        )
        vectors = provider.embed(["sample gemini embedding query"])
        assert len(vectors) == 1
        assert len(vectors[0]) == 768
        # Critical architectural finding: 768 != 1536
        assert len(vectors[0]) != settings.EMBEDDING_DIMENSIONS
        assert len(vectors[0]) != 1536
    finally:
        httpx.Client = original_client


def test_no_silent_truncation_or_padding_of_embeddings():
    """
    Ensures embeddings of mismatched dimensions must NEVER be silently padded with zeros
    or truncated, as this destroys cosine similarity distance properties.
    """
    gemini_vector_768 = [0.05] * 768
    expected_dim = 1536

    # Padding with zeros distorts magnitude and cosine angles:
    padded = gemini_vector_768 + [0.0] * (expected_dim - 768)
    assert len(padded) == 1536
    # Truncation drops dimensions:
    truncated = padded[:768]
    assert len(truncated) == 768

    # Safe design rule: dimensions must match exactly or fail explicitly
    def validate_embedding_dimension(vec: list[float], expected: int) -> bool:
        if len(vec) != expected:
            raise ValueError(
                f"Embedding dimension mismatch: provider returned {len(vec)} dimensions, "
                f"but database schema requires {expected} dimensions."
            )
        return True

    with pytest.raises(ValueError) as exc_info:
        validate_embedding_dimension(gemini_vector_768, expected_dim)

    assert "Embedding dimension mismatch: provider returned 768 dimensions" in str(exc_info.value)
    assert "requires 1536 dimensions" in str(exc_info.value)


def test_schema_vector_dimension_configured_at_1536():
    """
    Verifies that the DocumentChunk model defines the embedding column
    using settings.EMBEDDING_DIMENSIONS (1536).
    """
    column_type = DocumentChunk.__table__.columns["embedding"].type
    # CompatibleVector wraps length in dim attribute
    assert hasattr(column_type, "dim") or hasattr(column_type, "dimensions")
    dim = getattr(column_type, "dim", None) or getattr(column_type, "dimensions", None)
    assert dim == 1536


def test_embedding_service_rejects_mismatched_dimensions_with_sanitized_error():
    """
    Verifies that EmbeddingService explicitly detects dimension mismatches (e.g. 768 from Gemini)
    and raises EmbeddingDimensionMismatchError with error code LLM_EMBEDDING_DIMENSION_MISMATCH
    and status_code 502, before reaching database insertion or similarity search.
    """
    from app.core.exceptions import EmbeddingDimensionMismatchError
    from app.llm.base import BaseLLMProvider
    from app.rag.embeddings import EmbeddingService

    class MismatchedProvider(BaseLLMProvider):
        def generate(
            self,
            prompt: str,
            system_prompt: str | None = None,
            temperature: float | None = None,
            max_tokens: int | None = None,
            **kwargs,
        ) -> str:
            return ""

        def embed(self, texts: list[str]) -> list[list[float]]:
            # Emulates Gemini 768-dimensional output
            return [[0.02] * 768 for _ in texts]

    service = EmbeddingService(provider=MismatchedProvider())

    with pytest.raises(EmbeddingDimensionMismatchError) as exc_info:
        service.generate_embeddings(["test disaster recovery query"])

    err = exc_info.value
    assert err.code == "LLM_EMBEDDING_DIMENSION_MISMATCH"
    assert err.status_code == 502
    assert err.details["actual_dimensions"] == 768
    assert err.details["expected_dimensions"] == 1536
    assert "768 dimensions" in err.message
    assert "1536" in err.message


def test_embedding_service_handles_empty_batches_and_valid_dimensions():
    """
    Verifies that EmbeddingService returns [] for empty input without calling provider,
    and returns 1536-dimensional embeddings when matching.
    """
    from app.llm.base import BaseLLMProvider
    from app.rag.embeddings import EmbeddingService

    class ValidProvider(BaseLLMProvider):
        def generate(
            self,
            prompt: str,
            system_prompt: str | None = None,
            temperature: float | None = None,
            max_tokens: int | None = None,
            **kwargs,
        ) -> str:
            return ""

        def embed(self, texts: list[str]) -> list[list[float]]:
            return [[0.01] * 1536 for _ in texts]

    service = EmbeddingService(provider=ValidProvider())

    # Empty batch
    assert service.generate_embeddings([]) == []

    # Valid batch
    res = service.generate_embeddings(["first chunk", "second chunk"])
    assert len(res) == 2
    assert len(res[0]) == 1536
    assert len(res[1]) == 1536


def test_chunk_repository_create_many_rejects_mismatched_dimensions(db_session):
    """
    Verifies that ChunkRepository.create_many explicitly validates chunk embedding dimensions
    before persisting to database, raising EmbeddingDimensionMismatchError on 768 dimensions.
    """
    from app.core.exceptions import EmbeddingDimensionMismatchError
    from app.db.repositories.chunks import ChunkRepository
    from app.models.document_chunk import DocumentChunk

    repo = ChunkRepository(db_session)
    chunk = DocumentChunk(
        document_id="doc_mismatch_1",
        workspace_id="ws_mismatch_1",
        chunk_index=0,
        content="Test content",
        embedding=[0.02] * 768,  # Incompatible 768 dimension
    )

    with pytest.raises(EmbeddingDimensionMismatchError) as exc_info:
        repo.create_many([chunk])

    assert exc_info.value.code == "LLM_EMBEDDING_DIMENSION_MISMATCH"
    assert exc_info.value.details["actual_dimensions"] == 768
    assert exc_info.value.details["expected_dimensions"] == 1536


def test_chunk_repository_search_similar_rejects_mismatched_dimensions(db_session):
    """
    Verifies that ChunkRepository.search_similar explicitly validates query embedding dimensions
    before executing database similarity search, raising EmbeddingDimensionMismatchError on 768 dimensions.
    """
    from app.core.exceptions import EmbeddingDimensionMismatchError
    from app.db.repositories.chunks import ChunkRepository

    repo = ChunkRepository(db_session)
    mismatched_query_vec = [0.05] * 768

    with pytest.raises(EmbeddingDimensionMismatchError) as exc_info:
        repo.search_similar(
            workspace_id="ws_test",
            embedding=mismatched_query_vec,
            top_k=5,
        )

    assert exc_info.value.code == "LLM_EMBEDDING_DIMENSION_MISMATCH"
    assert exc_info.value.details["actual_dimensions"] == 768
    assert exc_info.value.details["expected_dimensions"] == 1536


def test_gemini_embedding_001_supports_1536_output_dimensionality():
    """
    Verifies that GeminiProvider configured with 'gemini-embedding-001' passes
    outputDimensionality=1536 in batchEmbedContents and returns L2-normalized 1536-dim vectors.
    """
    import json
    import math

    provider = GeminiProvider(
        api_key="AIzaSy-test-gemini-key",
        embedding_model="gemini-embedding-001",
        embedding_dimensions=1536,
    )

    def mock_gemini_001(request: httpx.Request) -> httpx.Response:
        assert "gemini-embedding-001:batchEmbedContents" in str(request.url)
        body = json.loads(request.content.decode("utf-8"))
        assert body["requests"][0]["model"] == "models/gemini-embedding-001"
        assert body["requests"][0]["outputDimensionality"] == 1536
        return httpx.Response(
            200,
            json={"embeddings": [{"values": [0.5] * 1536}]},
        )

    original_client = httpx.Client
    try:
        httpx.Client = lambda **kwargs: original_client(
            transport=httpx.MockTransport(mock_gemini_001), **kwargs
        )
        vectors = provider.embed(["postgres standby promotion procedure"])
        assert len(vectors) == 1
        assert len(vectors[0]) == 1536
        norm = math.sqrt(sum(v * v for v in vectors[0]))
        assert abs(norm - 1.0) < 1e-6
    finally:
        httpx.Client = original_client


def test_gemini_provider_structured_errors_for_invalid_key_and_unsupported_model():
    """
    Verifies structured errors for HTTP 400 API_KEY_INVALID, HTTP 404 unsupported model,
    and HTTP 429 quota exhaustion vs rate limits.
    """
    from app.core.exceptions import RecoverySimException

    provider = GeminiProvider(
        api_key="AIzaSy-bad-key",
        model="gemini-1.5-flash",
        embedding_model="gemini-embedding-001",
    )

    original_client = httpx.Client
    try:
        # 1. Invalid key via HTTP 400 API_KEY_INVALID
        def mock_invalid_key(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "code": 400,
                        "message": "API key not valid. Please pass a valid API key.",
                        "status": "INVALID_ARGUMENT",
                        "details": [{"reason": "API_KEY_INVALID"}],
                    }
                },
            )

        httpx.Client = lambda **kwargs: original_client(
            transport=httpx.MockTransport(mock_invalid_key), **kwargs
        )
        with pytest.raises(RecoverySimException) as exc_key:
            provider.embed(["test"])
        assert exc_key.value.code == "LLM_AUTHENTICATION_ERROR"
        assert exc_key.value.status_code == 502

        # 2. Unsupported model via HTTP 404
        def mock_unsupported(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                404,
                json={
                    "error": {
                        "code": 404,
                        "message": "models/gemini-1.5-flash is not found for API version v1beta",
                        "status": "NOT_FOUND",
                    }
                },
            )

        httpx.Client = lambda **kwargs: original_client(
            transport=httpx.MockTransport(mock_unsupported), **kwargs
        )
        with pytest.raises(RecoverySimException) as exc_model:
            provider.generate("test")
        assert exc_model.value.code == "LLM_MODEL_UNSUPPORTED"
        assert exc_model.value.status_code == 502

        # 3. Quota exhaustion via HTTP 429
        def mock_quota(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                429,
                json={
                    "error": {
                        "code": 429,
                        "message": "You exceeded your current quota, please check your plan and billing details.",
                        "status": "RESOURCE_EXHAUSTED",
                    }
                },
            )

        httpx.Client = lambda **kwargs: original_client(
            transport=httpx.MockTransport(mock_quota), **kwargs
        )
        with pytest.raises(RecoverySimException) as exc_quota:
            provider.generate("test")
        assert exc_quota.value.code == "LLM_QUOTA_EXHAUSTED"
        assert exc_quota.value.status_code == 502
    finally:
        httpx.Client = original_client


def test_inplace_reindex_document_chunks_without_deleting_database(db_session, test_workspace):
    """
    Verifies that DocumentIngestionPipeline.reindex_document_chunks safely re-embeds
    existing chunks in-place without deleting or resetting document or chunk records.
    """
    from app.models.document import Document
    from app.rag.ingestion import DocumentIngestionPipeline

    doc = Document(
        workspace_id=test_workspace.id,
        title="Failover Runbook",
        filename="failover.md",
        file_type="md",
        file_size_bytes=120,
        checksum_sha256="abc123def456",
        status="indexed",
        chunk_count=1,
    )
    db_session.add(doc)
    db_session.commit()
    db_session.refresh(doc)

    old_vec = [0.0] * 1536
    chunk = DocumentChunk(
        document_id=doc.id,
        workspace_id=test_workspace.id,
        chunk_index=0,
        content="Promote standby replica with pg_ctl promote.",
        token_count=8,
        embedding=old_vec,
    )
    db_session.add(chunk)
    db_session.commit()
    db_session.refresh(chunk)
    original_chunk_id = chunk.id

    pipeline = DocumentIngestionPipeline(db_session)
    res = pipeline.reindex_document_chunks(doc.id, test_workspace.id)

    assert res.status == "indexed"
    assert res.chunks_created == 1
    db_session.refresh(chunk)
    assert chunk.id == original_chunk_id
    assert chunk.embedding != old_vec
    assert len(chunk.embedding) == 1536
