import time

from sqlalchemy.orm import Session

from app.db.repositories.evaluations import EvaluationRepository
from app.models.evaluation import Evaluation
from app.rag.pipeline import RAGPipeline
from app.schemas.knowledge import (
    KnowledgeHistoryItem,
    KnowledgeQueryRequest,
    KnowledgeQueryResponse,
    SourceCitation,
)


class KnowledgeService:
    def __init__(self, db: Session):
        self.db = db
        self.rag_pipeline = RAGPipeline(db)
        self.eval_repo = EvaluationRepository(db)

    def query_knowledge(
        self, workspace_id: str, request: KnowledgeQueryRequest
    ) -> KnowledgeQueryResponse:
        start_time = time.perf_counter()
        response = self.rag_pipeline.query(workspace_id=workspace_id, request=request)
        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)

        # Log evaluation and full Q&A turn of retrieval answer
        eval_record = Evaluation(
            workspace_id=workspace_id,
            evaluation_type="rag_query_groundedness",
            score=1.0 if response.grounded else 0.2,
            metrics={
                "citations_count": len(response.citations),
                "missing_evidence": response.missing_evidence,
                "model": response.model,
                "latency_ms": latency_ms,
            },
            findings=[
                {
                    "query": request.query,
                    "answer": response.answer,
                    "grounded": response.grounded,
                    "missing_evidence": response.missing_evidence,
                    "model": response.model,
                    "citations": [c.model_dump() for c in response.citations],
                }
            ],
        )
        self.eval_repo.create(eval_record)

        return response

    def list_query_history(
        self, workspace_id: str, limit: int = 20
    ) -> list[KnowledgeHistoryItem]:
        records = (
            self.db.query(Evaluation)
            .filter(
                Evaluation.workspace_id == workspace_id,
                Evaluation.evaluation_type == "rag_query_groundedness",
            )
            .order_by(Evaluation.created_at.desc())
            .limit(limit)
            .all()
        )
        items: list[KnowledgeHistoryItem] = []
        for rec in records:
            finding = rec.findings[0] if rec.findings and len(rec.findings) > 0 else {}
            if not isinstance(finding, dict):
                continue
            metrics = rec.metrics if isinstance(rec.metrics, dict) else {}
            raw_citations = finding.get("citations") or []
            citations: list[SourceCitation] = []
            if isinstance(raw_citations, list):
                for c in raw_citations:
                    if isinstance(c, dict):
                        try:
                            citations.append(SourceCitation(**c))
                        except Exception:
                            pass

            grounded = bool(finding.get("grounded", rec.score >= 0.8))
            missing_evidence = bool(
                finding.get("missing_evidence", metrics.get("missing_evidence", not grounded))
            )
            answer_text = str(finding.get("answer") or "")
            model_name = str(finding.get("model") or metrics.get("model") or "unknown")
            latency = metrics.get("latency_ms")

            items.append(
                KnowledgeHistoryItem(
                    id=rec.id,
                    query=str(finding.get("query") or ""),
                    answer=answer_text,
                    grounded=grounded,
                    citations=citations,
                    missing_evidence=missing_evidence,
                    model=model_name,
                    latency_ms=float(latency) if isinstance(latency, (int, float)) else None,
                    created_at=rec.created_at,
                )
            )
        return items
