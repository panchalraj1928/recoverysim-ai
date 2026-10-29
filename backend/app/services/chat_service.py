from sqlalchemy.orm import Session

from app.rag.pipeline import RAGPipeline
from app.schemas.chat import ChatMessage, ChatRequest, ChatResponse
from app.schemas.knowledge import KnowledgeQueryRequest


class ChatService:
    def __init__(self, db: Session):
        self.rag_pipeline = RAGPipeline(db)

    def chat(self, workspace_id: str, request: ChatRequest) -> ChatResponse:
        # Find latest user query
        user_messages = [m for m in request.messages if m.role == "user"]
        last_query = user_messages[-1].content if user_messages else "Hello"

        rag_resp = self.rag_pipeline.query(
            workspace_id=workspace_id,
            request=KnowledgeQueryRequest(query=last_query, top_k=3),
        )

        return ChatResponse(
            message=ChatMessage(role="assistant", content=rag_resp.answer),
            citations=rag_resp.citations if request.include_citations else [],
            grounded=rag_resp.grounded,
        )
