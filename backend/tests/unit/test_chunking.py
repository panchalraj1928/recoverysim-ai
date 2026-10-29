from app.rag.chunking import TextChunker


def test_chunker_empty_and_whitespace_input():
    chunker = TextChunker(chunk_size=100, chunk_overlap=20)
    assert chunker.split_text("") == []
    assert chunker.split_text("   \n\n  \t  ") == []
    assert chunker.split_text("\n\n") == []


def test_chunker_splits_paragraphs():
    p1 = "Paragraph 1 with disaster recovery operational guidelines."
    p2 = "Paragraph 2 with database backup and replica failover instructions."
    text = f"{p1}\n\n{p2}"

    chunker = TextChunker(chunk_size=100, chunk_overlap=10)
    chunks = chunker.split_text(text)

    assert len(chunks) == 2
    assert chunks[0].index == 0
    assert chunks[1].index == 1
    assert p1 in chunks[0].content
    assert p2 in chunks[1].content


def test_chunker_handles_long_unbroken_text():
    long_text = "A" * 500
    chunker = TextChunker(chunk_size=200, chunk_overlap=50)
    chunks = chunker.split_text(long_text)

    assert len(chunks) > 1
    for idx, c in enumerate(chunks):
        assert c.index == idx
        assert len(c.content) <= 200
        assert c.token_count > 0

    # Explicit adjacent chunk overlap assertion
    assert chunks[0].content[-50:] == chunks[1].content[:50]


def test_chunker_zero_overlap_configuration():
    text = "A" * 20 + "B" * 20 + "C" * 20
    chunker = TextChunker(chunk_size=20, chunk_overlap=0)
    chunks = chunker.split_text(text)

    assert len(chunks) == 3
    assert chunks[0].content == "A" * 20
    assert chunks[1].content == "B" * 20
    assert chunks[2].content == "C" * 20
    assert "".join(c.content for c in chunks) == text


def test_chunker_markdown_and_code_content():
    markdown_doc = (
        "# Disaster Recovery Runbook\n\n"
        "## Phase 1: Assessment\n"
        "Verify node availability and replica lag metrics.\n\n"
        "```bash\n"
        "kubectl get pods -n production\n"
        "pg_isready -h db-replica.internal\n"
        "```\n\n"
        "## Phase 2: Promotion\n"
        "Execute cluster standby promotion command immediately."
    )

    chunker = TextChunker(chunk_size=150, chunk_overlap=20)
    chunks = chunker.split_text(markdown_doc)

    assert len(chunks) >= 2
    all_content = " ".join(c.content for c in chunks)
    assert "Disaster Recovery Runbook" in all_content
    assert "kubectl get pods" in all_content
    assert "pg_isready" in all_content
    assert "Execute cluster standby promotion" in all_content

    # Verify atomic fenced code block preservation
    code_chunks = [c for c in chunks if "kubectl get pods" in c.content]
    assert len(code_chunks) == 1
    assert code_chunks[0].content.startswith("```bash")
    assert code_chunks[0].content.endswith("```")

    # Verify stable 0-indexed ordering
    for idx, c in enumerate(chunks):
        assert c.index == idx


def test_chunker_deterministic_output():
    text = (
        "Incident 402 mitigation runbook.\n\n"
        "Step 1: Check upstream load balancer status.\n\n"
        "Step 2: Isolate unhealthy ingress nodes from traffic pool.\n\n"
        "Step 3: Route incoming traffic to fallback availability zone."
    )
    chunker = TextChunker(chunk_size=120, chunk_overlap=15)

    run_1 = chunker.split_text(text)
    run_2 = chunker.split_text(text)

    assert len(run_1) == len(run_2)
    for c1, c2 in zip(run_1, run_2, strict=True):
        assert c1.index == c2.index
        assert c1.content == c2.content
        assert c1.token_count == c2.token_count


def test_chunker_metadata_preservation():
    p1 = "First operational note line 1 with system guidance."
    p2 = "Second operational note line 2 with failover steps."
    text = f"{p1}\n\n{p2}"
    base_meta = {"document_id": "doc_123", "workspace_id": "ws_abc"}

    chunker = TextChunker(chunk_size=60, chunk_overlap=5)
    chunks = chunker.split_text(text, base_metadata=base_meta)

    assert len(chunks) == 2

    for c in chunks:
        assert c.metadata["document_id"] == "doc_123"
        assert c.metadata["workspace_id"] == "ws_abc"

    # Verify metadata is not shared mutably between chunks
    chunks[0].metadata["document_id"] = "modified"
    assert chunks[1].metadata["document_id"] == "doc_123"
