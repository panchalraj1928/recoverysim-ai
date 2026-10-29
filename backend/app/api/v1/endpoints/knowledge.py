from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.exceptions import RecoverySimException
from app.db.session import get_db
from app.dependencies import get_current_workspace_id
from app.schemas.knowledge import (
    KnowledgeHistoryItem,
    KnowledgeQueryRequest,
    KnowledgeQueryResponse,
)
from app.services.knowledge_service import KnowledgeService

router = APIRouter()


@router.get("/history", response_model=list[KnowledgeHistoryItem], tags=["Knowledge"])
def list_knowledge_query_history(
    limit: int = 20,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> list[KnowledgeHistoryItem]:
    """Lists recent RAG knowledge base queries and grounded answers for the workspace."""
    service = KnowledgeService(db)
    return service.list_query_history(workspace_id=workspace_id, limit=min(max(limit, 1), 100))


@router.post("/query", response_model=KnowledgeQueryResponse, tags=["Knowledge"])
def query_knowledge_base(
    request: KnowledgeQueryRequest,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> KnowledgeQueryResponse:
    """Queries indexed operational documents and runbooks using RAG with source citations."""
    service = KnowledgeService(db)
    try:
        return service.query_knowledge(workspace_id=workspace_id, request=request)
    except RecoverySimException:
        raise
    except Exception as exc:
        raise RecoverySimException(
            message=f"Failed to process knowledge base query: {str(exc)}",
            code="KNOWLEDGE_QUERY_FAILED",
            status_code=500,
        ) from exc
