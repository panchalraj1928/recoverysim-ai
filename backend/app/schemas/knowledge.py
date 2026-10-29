from datetime import datetime

from pydantic import BaseModel, Field


class KnowledgeQueryRequest(BaseModel):
    query: str = Field(..., min_length=3, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)
    similarity_threshold: float | None = Field(default=0.6, ge=0.0, le=1.0)
    document_ids: list[str] | None = None


class SourceCitation(BaseModel):
    document_id: str
    document_title: str
    chunk_index: int
    score: float
    snippet: str


class KnowledgeQueryResponse(BaseModel):
    query: str
    answer: str
    grounded: bool
    citations: list[SourceCitation]
    missing_evidence: bool = False
    model: str


class KnowledgeHistoryItem(BaseModel):
    id: str
    query: str
    answer: str
    grounded: bool
    citations: list[SourceCitation] = Field(default_factory=list)
    missing_evidence: bool = False
    model: str = "unknown"
    latency_ms: float | None = None
    created_at: datetime
