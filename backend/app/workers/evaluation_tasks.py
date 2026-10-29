from typing import Any

from app.db.session import SessionLocal
from app.schemas.evaluation import EvaluationCreate
from app.services.evaluation_service import EvaluationService
from app.workers.celery_app import celery_app


@celery_app.task(name="tasks.record_evaluation")
def async_record_evaluation(
    eval_payload: dict[str, Any],
    workspace_id: str,
) -> dict[str, Any]:
    """Records evaluation metrics asynchronously."""
    db = SessionLocal()
    try:
        service = EvaluationService(db)
        create_data = EvaluationCreate(**eval_payload)
        ev = service.record_evaluation(workspace_id=workspace_id, data=create_data)
        return {"evaluation_id": ev.id, "score": ev.score}
    finally:
        db.close()
