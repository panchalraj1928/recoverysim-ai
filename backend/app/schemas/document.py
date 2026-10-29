from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class DocumentBase(BaseModel):
    title: str
    filename: str
    file_type: str
    metadata_json: dict[str, Any] | None = None


class DocumentCreate(DocumentBase):
    file_size_bytes: int
    checksum_sha256: str


class DocumentChunkResponse(BaseModel):
    id: str
    chunk_index: int
    content: str
    token_count: int
    metadata_json: dict[str, Any] | None = None

    model_config = ConfigDict(from_attributes=True)


class DocumentResponse(DocumentBase):
    id: str
    workspace_id: str
    file_size_bytes: int
    checksum_sha256: str
    status: str
    chunk_count: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DocumentDetailResponse(DocumentResponse):
    chunks: list[DocumentChunkResponse] = []
