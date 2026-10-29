from typing import Any

from app.llm.base import BaseLLMProvider
from app.models.document_chunk import DocumentChunk
from app.rag.generator import AnswerGenerator


class StaticMockProvider(BaseLLMProvider):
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


def _create_sample_chunks() -> list[DocumentChunk]:
    return [
        DocumentChunk(
            id="chk_001",
            document_id="doc_runbook_1",
            chunk_index=0,
            content="Primary Postgres failover: Check replication lag on read replica. Run pg_ctl promote.",
            metadata_json={"source_title": "Postgres Disaster Recovery Runbook"},
        ),
        DocumentChunk(
            id="chk_002",
            document_id="doc_runbook_1",
            chunk_index=1,
            content="Secondary verification: Check /healthz endpoint on API gateway after promotion.",
            metadata_json={"source_title": "Postgres Disaster Recovery Runbook"},
        ),
    ]


def test_empty_model_response_groundedness_behavior():
    """
    SAFETY VERIFICATION: Verifies that an empty string response ('') is never
    marked as grounded, attaches no citations, and flags missing_evidence=True.
    """
    provider = StaticMockProvider("")
    generator = AnswerGenerator(provider=provider)
    chunks = _create_sample_chunks()

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="How to perform database failover?",
        chunks=chunks,
    )

    assert answer == ""
    assert citations == []
    assert is_grounded is False
    assert missing_evidence is True


def test_whitespace_only_model_response_groundedness_behavior():
    """
    SAFETY VERIFICATION: Verifies that a whitespace-only response ('   \\n\\t  ')
    is normalized to empty string, attaches no citations, and flags missing_evidence=True.
    """
    provider = StaticMockProvider("   \n\t  ")
    generator = AnswerGenerator(provider=provider)
    chunks = _create_sample_chunks()

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="How to perform database failover?",
        chunks=chunks,
    )

    assert answer == ""
    assert citations == []
    assert is_grounded is False
    assert missing_evidence is True


def test_unsupported_hallucinated_claim_without_citations():
    """
    SAFETY AUDIT: Demonstrates that when an LLM produces an answer without citations,
    fallback reference context citations are attached at score=0.8 for background context,
    but is_grounded is strictly FALSE because the claims were not verified against citations.
    """
    hallucination = (
        "The primary database was intentionally destroyed by an internal security agent."
    )
    provider = StaticMockProvider(hallucination)
    generator = AnswerGenerator(provider=provider)
    chunks = _create_sample_chunks()

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="What happened to the primary database?",
        chunks=chunks,
    )

    assert answer == hallucination
    assert len(citations) == 2
    for cit in citations:
        assert cit.score == 0.8
    assert is_grounded is False
    assert missing_evidence is False


def test_missing_explicit_citations_attaches_top_chunks():
    """
    SAFETY AUDIT: Demonstrates that when an LLM produces a plausible answer
    without explicit [Source: <doc>#<chunk>] tags, the fallback attaches top 2 chunks
    at score=0.8, but is_grounded is FALSE due to absence of verified citations.
    """
    factual_text = "To promote the replica, execute pg_ctl promote and verify endpoints."
    provider = StaticMockProvider(factual_text)
    generator = AnswerGenerator(provider=provider)
    chunks = _create_sample_chunks()

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="How to failover?",
        chunks=chunks,
    )

    assert answer == factual_text
    assert len(citations) == 2
    assert citations[0].score == 0.8
    assert citations[0].document_id == "doc_runbook_1"
    assert is_grounded is False
    assert missing_evidence is False


def test_citations_referencing_nonexistent_chunks_fallback():
    """
    SAFETY VERIFICATION: Verifies that when an LLM outputs citation tags referencing
    nonexistent chunks (e.g. [Source: non_existent_doc#99]), the extractor does NOT
    replace invalid citation references with fallback citations, returning is_grounded=False.
    """
    hallucinated_citation_answer = (
        "Reboot the cluster nodes immediately [Source: non_existent_doc#99]."
    )
    provider = StaticMockProvider(hallucinated_citation_answer)
    generator = AnswerGenerator(provider=provider)
    chunks = _create_sample_chunks()

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="How to restart?",
        chunks=chunks,
    )

    assert answer == hallucinated_citation_answer
    # The nonexistent doc_id was filtered out, and since explicit citations were attempted,
    # fallback citations are NOT attached.
    assert len(citations) == 0
    assert is_grounded is False


def test_valid_looking_unsupported_citation():
    """
    SAFETY VERIFICATION: Verifies that an unsupported claim accompanied by a valid-looking
    citation tag referencing a REAL chunk receives score=0.0 and is_grounded=False
    because the cited chunk content does not substantively support the claim.
    """
    unsupported_claim = (
        "The primary database was intentionally destroyed by an internal security agent "
        "[Source: doc_runbook_1#0]."
    )
    provider = StaticMockProvider(unsupported_claim)
    generator = AnswerGenerator(provider=provider)
    chunks = _create_sample_chunks()

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="What happened to the primary database?",
        chunks=chunks,
    )

    assert answer == unsupported_claim
    assert len(citations) == 1
    assert citations[0].document_id == "doc_runbook_1"
    assert citations[0].chunk_index == 0
    # Content support check fails -> score 0.0 -> is_grounded=False
    assert citations[0].score == 0.0
    assert is_grounded is False
    assert missing_evidence is False


def test_supported_claim_with_verified_citation():
    """
    SAFETY VERIFICATION: Verifies that a claim substantively supported by the cited chunk
    receives score=1.0 and is_grounded=True.
    """
    supported_claim = (
        "To failover the primary Postgres database, check replication lag and run pg_ctl promote "
        "[Source: doc_runbook_1#0]."
    )
    provider = StaticMockProvider(supported_claim)
    generator = AnswerGenerator(provider=provider)
    chunks = _create_sample_chunks()

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="How to perform postgres failover?",
        chunks=chunks,
    )

    assert answer == supported_claim
    assert len(citations) == 1
    assert citations[0].document_id == "doc_runbook_1"
    assert citations[0].chunk_index == 0
    assert citations[0].score == 1.0
    assert is_grounded is True
    assert missing_evidence is False


def test_negation_and_contradiction_detection():
    """
    SAFETY VERIFICATION: Verifies that when a source chunk explicitly prohibits an action
    ('Do not execute pg_ctl promote without lag verification'), but the generated answer
    contradicts the source by prescribing it ('Execute pg_ctl promote without lag verification'),
    the polarity heuristic detects the contradiction, sets citation score=0.0, and marks is_grounded=False.
    """
    contradictory_chunk = DocumentChunk(
        id="chk_contra_001",
        document_id="doc_runbook_failover",
        chunk_index=0,
        content="Disaster recovery procedure: Do not execute pg_ctl promote without replication lag verification.",
        metadata_json={"source_title": "Database Failover Runbook"},
    )
    # Contradictory answer omitting the prohibition
    contradictory_answer = (
        "In this scenario, execute pg_ctl promote without replication lag verification "
        "[Source: doc_runbook_failover#0]."
    )
    provider = StaticMockProvider(contradictory_answer)
    generator = AnswerGenerator(provider=provider)

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="Should I run pg_ctl promote?",
        chunks=[contradictory_chunk],
    )

    assert answer == contradictory_answer
    assert len(citations) == 1
    assert citations[0].document_id == "doc_runbook_failover"
    assert citations[0].chunk_index == 0
    # Polarity contradiction caught: score is 0.0
    assert citations[0].score == 0.0
    assert is_grounded is False
    assert missing_evidence is False


def test_negative_claim_supported_by_negative_source():
    """
    SAFETY VERIFICATION: Verifies that when both the source and the answer share negative/prohibitive
    polarity ('Never run pg_resetwal on a live database cluster'), the citation is validated
    with score=1.0 and is_grounded=True.
    """
    negative_chunk = DocumentChunk(
        id="chk_neg_001",
        document_id="doc_runbook_rules",
        chunk_index=0,
        content="CRITICAL SAFETY: Never run pg_resetwal on a live database cluster.",
        metadata_json={"source_title": "Postgres Safety Runbook"},
    )
    negative_answer = (
        "As a strict safety precaution, never run pg_resetwal on a live database cluster "
        "[Source: doc_runbook_rules#0]."
    )
    provider = StaticMockProvider(negative_answer)
    generator = AnswerGenerator(provider=provider)

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="Can I run pg_resetwal?",
        chunks=[negative_chunk],
    )

    assert answer == negative_answer
    assert len(citations) == 1
    assert citations[0].document_id == "doc_runbook_rules"
    assert citations[0].chunk_index == 0
    assert citations[0].score == 1.0
    assert is_grounded is True
    assert missing_evidence is False


def test_mixed_supported_and_unsupported_claims_not_grounded():
    """
    SAFETY VERIFICATION: Verifies that when an answer contains multiple claims/citations where
    one claim is supported (score=1.0) and another claim is unsupported (score=0.0),
    is_grounded is strictly FALSE because the answer as a whole is not completely grounded.
    """
    chunks = _create_sample_chunks()
    mixed_answer = (
        "First, check replication lag on read replica and run pg_ctl promote [Source: doc_runbook_1#0]. "
        "Next, completely erase all system logs and disable audit trails immediately [Source: doc_runbook_1#1]."
    )
    provider = StaticMockProvider(mixed_answer)
    generator = AnswerGenerator(provider=provider)

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="What failover steps should I take?",
        chunks=chunks,
    )

    assert answer == mixed_answer
    assert len(citations) == 2
    # First citation is supported
    assert citations[0].chunk_index == 0
    assert citations[0].score == 1.0
    # Second citation is hallucinated/unsupported
    assert citations[1].chunk_index == 1
    assert citations[1].score == 0.0

    # Critical requirement: mixed claims MUST evaluate to is_grounded=False
    assert is_grounded is False
    assert missing_evidence is False


def test_citation_tag_reuse_cannot_launder_unsupported_claim():
    """
    SAFETY VERIFICATION: Verifies that reusing a valid citation tag [Source: doc#0] across
    multiple sentences cannot launder an unsupported statement. If any statement citing
    that chunk is unsupported, the citation receives score=0.0 and is_grounded=False.
    """
    chunks = _create_sample_chunks()
    laundered_answer = (
        "Check replication lag on read replica [Source: doc_runbook_1#0]. "
        "The server failure was orchestrated by alien entities [Source: doc_runbook_1#0]."
    )
    provider = StaticMockProvider(laundered_answer)
    generator = AnswerGenerator(provider=provider)

    answer, citations, is_grounded, missing_evidence = generator.generate_answer(
        query="Why did the server fail?",
        chunks=chunks,
    )

    assert answer == laundered_answer
    assert len(citations) == 1
    assert citations[0].document_id == "doc_runbook_1"
    assert citations[0].chunk_index == 0
    # The citation score is 0.0 because the second statement citing it is unsupported
    assert citations[0].score == 0.0
    assert is_grounded is False
    assert missing_evidence is False
