from typing import Any

from app.db.session import SessionLocal
from app.schemas.simulation import SimulationCreate
from app.services.simulation_service import SimulationService
from app.workers.celery_app import celery_app


@celery_app.task(name="tasks.run_simulation")
def async_run_simulation(
    simulation_payload: dict[str, Any],
    workspace_id: str,
) -> dict[str, Any]:
    """Runs controlled simulation scenarios asynchronously in worker pool."""
    db = SessionLocal()
    try:
        service = SimulationService(db)
        create_data = SimulationCreate(**simulation_payload)
        sim = service.trigger_simulation(workspace_id=workspace_id, data=create_data)
        return {"simulation_id": sim.id, "status": sim.status, "results": sim.results}
    finally:
        db.close()
