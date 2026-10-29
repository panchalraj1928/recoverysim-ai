from typing import Any

from app.db.session import SessionLocal
from app.services.ingestion_service import IngestionService
from app.workers.celery_app import celery_app


@celery_app.task(
    name="tasks.ingest_document",
    bind=True,
    max_retries=3,
    default_retry_delay=5,
)
def async_ingest_document(
    self,
    document_id: str,
    workspace_id: str,
    raw_content_b64: str,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> dict[str, Any]:
    """Asynchronously ingests and embeds large documents in a background worker."""
    import base64

    raw_bytes = base64.b64decode(raw_content_b64.encode("ascii"))
    db = SessionLocal()
    try:
        service = IngestionService(db)
        resp = service.ingest_document(
            document_id=document_id,
            workspace_id=workspace_id,
            raw_content=raw_bytes,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
        return resp.model_dump()
    except Exception as exc:
        raise self.retry(exc=exc)
    finally:
        db.close()
