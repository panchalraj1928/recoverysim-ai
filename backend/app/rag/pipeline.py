from sqlalchemy.orm import Session

from app.core.config import settings
from app.rag.generator import AnswerGenerator
from app.rag.guardrails import RAGGuardrails
from app.rag.query_rewriter import QueryRewriter
from app.rag.reranker import Reranker
from app.rag.retriever import Retriever
from app.schemas.knowledge import KnowledgeQueryRequest, KnowledgeQueryResponse


class RAGPipeline:
    """Full-cycle Retrieval-Augmented Generation pipeline."""

    def __init__(
        self,
        db: Session,
        retriever: Retriever | None = None,
        generator: AnswerGenerator | None = None,
    ):
        self.db = db
        self.retriever = retriever or Retriever(db)
        self.generator = generator or AnswerGenerator()

    def query(self, workspace_id: str, request: KnowledgeQueryRequest) -> KnowledgeQueryResponse:
        # 1. Guardrails check
        sanitized_query = RAGGuardrails.validate_query(request.query)

        # 2. Query rewrite / expansion
        expanded_query = QueryRewriter.rewrite(sanitized_query)

        # 3. Retrieve relevant chunks
        top_k = request.top_k or settings.VECTOR_TOP_K
        threshold = request.similarity_threshold or settings.VECTOR_SIMILARITY_THRESHOLD
        chunks = self.retriever.retrieve(
            workspace_id=workspace_id,
            query=expanded_query,
            top_k=top_k * 2,  # Fetch slightly wider pool for reranker
            threshold=threshold,
            document_ids=request.document_ids,
        )

        # 4. Rerank candidate chunks
        reranked_chunks = Reranker.rerank(expanded_query, chunks, top_n=top_k)

        # 5. Generate grounded answer
        answer, citations, is_grounded, missing_evidence = self.generator.generate_answer(
            query=sanitized_query,
            chunks=reranked_chunks,
        )

        model_name = getattr(self.generator, "model_name", settings.LLM_MODEL)
        return KnowledgeQueryResponse(
            query=request.query,
            answer=answer,
            grounded=is_grounded,
            citations=citations,
            missing_evidence=missing_evidence,
            model=model_name,
        )
