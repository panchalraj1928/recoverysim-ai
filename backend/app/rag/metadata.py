from typing import Any

from app.utils.timestamps import utc_now_iso


class MetadataBuilder:
    """Standardizes metadata schemas attached to documents and individual chunks."""

    @staticmethod
    def build_document_metadata(
        document_id: str,
        workspace_id: str,
        title: str,
        filename: str,
        file_type: str,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        meta = {
            "document_id": document_id,
            "workspace_id": workspace_id,
            "title": title,
            "filename": filename,
            "file_type": file_type,
            "indexed_at": utc_now_iso(),
        }
        if extra:
            meta.update(extra)
        return meta

    @staticmethod
    def build_chunk_metadata(
        document_id: str,
        chunk_index: int,
        document_title: str,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        meta = {
            "document_id": document_id,
            "chunk_index": chunk_index,
            "source_title": document_title,
        }
        if extra:
            meta.update(extra)
        return meta
