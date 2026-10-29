from pydantic import BaseModel, Field


class IngestionRequest(BaseModel):
    document_id: str
    chunk_size: int | None = Field(default=None, ge=100, le=4000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=1000)


class IngestionResponse(BaseModel):
    document_id: str
    status: str
    chunks_created: int
    total_tokens: int
    duration_ms: float
    message: str
