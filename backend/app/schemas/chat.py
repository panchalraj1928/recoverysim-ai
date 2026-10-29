from pydantic import BaseModel, Field

from app.schemas.knowledge import SourceCitation


class ChatMessage(BaseModel):
    role: str = Field(..., pattern="^(system|user|assistant)$")
    content: str = Field(..., min_length=1)


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    stream: bool = False
    include_citations: bool = True


class ChatResponse(BaseModel):
    message: ChatMessage
    citations: list[SourceCitation] = []
    grounded: bool = False
