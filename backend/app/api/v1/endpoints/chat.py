from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.dependencies import get_current_workspace_id
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.chat_service import ChatService

router = APIRouter()


@router.post("/", response_model=ChatResponse, tags=["Chat"])
def chat_with_incident_assistant(
    request: ChatRequest,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> ChatResponse:
    """Conversational incident assistant with grounded runbook retrieval and citations."""
    service = ChatService(db)
    return service.chat(workspace_id=workspace_id, request=request)
