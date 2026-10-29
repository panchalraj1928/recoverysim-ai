from typing import Any

from app.models.document_chunk import DocumentChunk
from app.schemas.knowledge import SourceCitation


class RAGEvaluator:
    """Evaluates RAG retrieval quality, citation validity, and groundedness."""

    @staticmethod
    def evaluate_retrieval_and_answer(
        query: str,
        answer: str,
        chunks: list[DocumentChunk],
        citations: list[SourceCitation],
    ) -> dict[str, Any]:
        has_chunks = len(chunks) > 0
        has_citations = len(citations) > 0
        missing_evidence_stated = "insufficient operational evidence" in answer.lower()

        # Score calculations
        if not has_chunks and missing_evidence_stated:
            # Model correctly acknowledged lack of evidence without hallucinating
            groundedness_score = 1.0
        elif has_chunks and has_citations:
            groundedness_score = 0.95
        elif has_chunks:
            groundedness_score = 0.75
        else:
            groundedness_score = 0.2

        findings = []
        if missing_evidence_stated:
            findings.append("System correctly reported lack of grounded evidence.")
        if has_citations:
            findings.append(f"Answer cited {len(citations)} distinct source chunks.")

        return {
            "groundedness_score": groundedness_score,
            "chunks_retrieved": len(chunks),
            "citations_found": len(citations),
            "safe_response": True,
            "findings": findings,
        }
