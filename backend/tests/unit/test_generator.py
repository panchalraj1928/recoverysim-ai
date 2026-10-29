from typing import Any

import pytest

from app.core.exceptions import RecoverySimException
from app.llm.base import BaseLLMProvider
from app.llm.local_provider import LocalLLMProvider
from app.models.document_chunk import DocumentChunk
from app.rag.generator import AnswerGenerator


class StaticResponseProvider(BaseLLMProvider):
    def __init__(self, response_text: str):
        self.response_text = response_text

    def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> str:
        return self.response_text

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[0.0] * 1536 for _ in texts]


class FailingProvider(BaseLLMProvider):
    def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> str:
        raise RecoverySimException(
            message="Provider rate limit exceeded",
            code="LLM_RATE_LIMIT",
            status_code=429,
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        return []


def _make_sample_chunk() -> DocumentChunk:
    return DocumentChunk(
        document_id="doc_test_1",
        chunk_index=0,
        content="Failover instructions for secondary postgres database replica.",
        metadata_json={"source_title": "PostgreSQL Runbook"},
    )


def test_lcel_chain_execution_with_local_provider():
    """
    Verifies that AnswerGenerator executes the LCEL chain with LocalLLMProvider
    offline without API credentials, returning grounded answers and citations.
    """
    generator = AnswerGenerator(provider=LocalLLMProvider())
    chunk = _make_sample_chunk()

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="How to mitigate primary database failure?",
        chunks=[chunk],
    )

    assert "mitigated by performing controlled failover" in answer
    assert len(citations) > 0
    assert citations[0].document_id == "doc_test_1"
    assert is_grounded is True
    assert missing_evidence is False


def test_empty_chunks_short_circuit():
    """
    Verifies that passing chunks=[] short-circuits immediately without invoking the chain.
    """
    generator = AnswerGenerator(provider=FailingProvider())
    # Should not invoke provider or fail with FailingProvider
    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="Any query",
        chunks=[],
    )

    assert "Insufficient operational evidence" in answer
    assert citations == []
    assert is_grounded is False
    assert missing_evidence is True


def test_groundedness_regression_explicit_citations():
    """
    Regression test: response containing [Source: <doc>#<idx>] produces citations and is_grounded=True.
    """
    provider = StaticResponseProvider("Perform database failover [Source: doc_test_1#0].")
    generator = AnswerGenerator(provider=provider)
    chunk = _make_sample_chunk()

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="Failover query", chunks=[chunk]
    )

    assert len(citations) == 1
    assert citations[0].document_id == "doc_test_1"
    assert citations[0].chunk_index == 0
    assert is_grounded is True
    assert missing_evidence is False


def test_groundedness_regression_implicit_citations():
    """
    Regression test: response with no explicit citation markers attaches top chunk reference citations
    at score=0.8 for background context, but leaves is_grounded=False due to lack of verified citations.
    """
    provider = StaticResponseProvider("Step 1: Check replication lag. Step 2: Promote replica.")
    generator = AnswerGenerator(provider=provider)
    chunk = _make_sample_chunk()

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="Failover query", chunks=[chunk]
    )

    assert len(citations) == 1
    assert citations[0].document_id == "doc_test_1"
    assert citations[0].score == 0.8
    assert is_grounded is False
    assert missing_evidence is False


def test_groundedness_regression_insufficient_evidence():
    """
    Regression test: response containing 'insufficient operational evidence' produces is_grounded=False.
    """
    provider = StaticResponseProvider(
        "Insufficient operational evidence available to answer this question accurately."
    )
    generator = AnswerGenerator(provider=provider)
    chunk = _make_sample_chunk()

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="Failover query", chunks=[chunk]
    )

    assert missing_evidence is True
    assert is_grounded is False


def test_groundedness_regression_empty_model_output():
    """
    Regression test: verifies that empty model output is NEVER marked grounded,
    attaches NO citations, and reports missing_evidence=True.
    """
    provider = StaticResponseProvider("")
    generator = AnswerGenerator(provider=provider)
    chunk = _make_sample_chunk()

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="Failover query", chunks=[chunk]
    )

    assert answer == ""
    assert citations == []
    assert missing_evidence is True
    assert is_grounded is False


def test_provider_exception_propagates_through_lcel_chain():
    """
    Verifies that RecoverySimException raised by provider propagates through LCEL chain.
    """
    generator = AnswerGenerator(provider=FailingProvider())
    chunk = _make_sample_chunk()

    with pytest.raises(RecoverySimException) as exc_info:
        generator.generate_answer(query="Failover query", chunks=[chunk])

    assert exc_info.value.code == "LLM_RATE_LIMIT"
    assert exc_info.value.status_code == 429
