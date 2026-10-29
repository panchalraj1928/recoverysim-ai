# RecoverySim AI — Retrieval-Augmented Generation (RAG) Pipeline

The RAG pipeline provides grounded, citation-backed answers to disaster recovery queries.

## Ingestion Architecture

```text
[Document Upload] 
       │
       ▼
[Safe DocumentLoader] ──> Check file extensions & size limits (< 25MB)
       │
       ▼
[DocumentParser]     ──> Extract text & sanitize content
       │
       ▼
[TextChunker]        ──> Split on paragraph boundaries (size: 1000, overlap: 150)
       │
       ▼
[EmbeddingService]   ──> Batch embedding generation (OpenAI / Gemini / Local)
       │
       ▼
[VectorStore]        ──> Store DocumentChunks in PostgreSQL with pgvector
```

## Retrieval & Grounding Rules

1. **Adversarial Guardrails**: Queries are scanned for injection patterns (`ignore instructions`, boundary escapes).
2. **Deterministic Citations**: Answers must cite source chunks: `[Source: <doc_id>#<chunk_idx>]`.
3. **No Hallucination Fallback**: If retrieved chunks lack sufficient operational evidence, the assistant states:
   > *"Insufficient operational evidence available to answer this question accurately."*
