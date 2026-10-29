from app.models.document_chunk import DocumentChunk


class Reranker:
    """Reranks retrieved candidate chunks based on lexical keyword density and relevance."""

    @staticmethod
    def rerank(query: str, chunks: list[DocumentChunk], top_n: int = 5) -> list[DocumentChunk]:
        if not chunks:
            return []

        query_terms = set(query.lower().split())

        def score_chunk(chunk: DocumentChunk) -> float:
            content_lower = chunk.content.lower()
            matches = sum(1 for term in query_terms if term in content_lower)
            return matches

        sorted_chunks = sorted(chunks, key=score_chunk, reverse=True)
        return sorted_chunks[:top_n]
