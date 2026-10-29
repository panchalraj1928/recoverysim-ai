from app.models.document_chunk import DocumentChunk
from app.rag.citations import CitationExtractor


def test_extract_explicit_citations():
    chunk = DocumentChunk(
        id="chk_001",
        document_id="doc_abc",
        workspace_id="ws_1",
        chunk_index=0,
        content="Primary database failover procedure steps.",
        token_count=10,
        metadata_json={"source_title": "Database Runbook"},
    )

    answer = "To recover the service, promote the replica [Source: doc_abc#0]."
    citations = CitationExtractor.extract_citations(answer, [chunk])

    assert len(citations) == 1
    assert citations[0].document_id == "doc_abc"
    assert citations[0].chunk_index == 0
    assert citations[0].document_title == "Database Runbook"


def test_citation_fallback_when_unformatted():
    chunk = DocumentChunk(
        id="chk_002",
        document_id="doc_xyz",
        workspace_id="ws_1",
        chunk_index=1,
        content="Service restart instruction details.",
        token_count=8,
        metadata_json={"source_title": "Worker Guide"},
    )

    answer = "Restart the worker service to clear memory buffer."
    citations = CitationExtractor.extract_citations(answer, [chunk])

    assert len(citations) == 1
    assert citations[0].document_id == "doc_xyz"
