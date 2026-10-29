from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import settings


class Chunk:
    def __init__(self, index: int, content: str, token_count: int, metadata: dict[str, Any]):
        self.index = index
        self.content = content
        self.token_count = token_count
        self.metadata = metadata


class TextChunker:
    """Recursively splits text on natural boundaries with configurable overlap using LangChain text splitters."""

    def __init__(
        self,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
        separators: list[str] | None = None,
    ):
        self.chunk_size = chunk_size if chunk_size is not None else settings.DOCUMENT_CHUNK_SIZE
        self.chunk_overlap = (
            chunk_overlap if chunk_overlap is not None else settings.DOCUMENT_CHUNK_OVERLAP
        )
        self.separators = separators if separators is not None else ["\n\n", "\n", " ", ""]
        self._splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            separators=self.separators,
        )

    def split_text(self, text: str, base_metadata: dict[str, Any] | None = None) -> list[Chunk]:
        if not text or not text.strip():
            return []

        metadata = base_metadata or {}
        split_segments = self._splitter.split_text(text)

        chunks: list[Chunk] = []
        for segment in split_segments:
            cleaned = segment.strip()
            if not cleaned:
                continue
            token_count = max(1, len(cleaned) // 4)
            chunks.append(
                Chunk(
                    index=len(chunks),
                    content=cleaned,
                    token_count=token_count,
                    metadata=dict(metadata),
                )
            )

        return chunks
