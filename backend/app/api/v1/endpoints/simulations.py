from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.db.session import get_db
from app.dependencies import get_current_workspace_id, require_role
from app.models.user import User
from app.schemas.simulation import SimulationCreate, SimulationResponse
from app.services.simulation_service import SimulationService
from app.simulation.registry import ScenarioRegistry

router = APIRouter()


@router.get("/scenarios", tags=["Simulations"])
def list_available_scenarios():
    """Lists all permitted reliability and disaster simulation scenarios."""
    return ScenarioRegistry.list_available_scenarios()


@router.get("/", response_model=list[SimulationResponse], tags=["Simulations"])
def list_simulations(
    project_id: str | None = Query(None),
    status: str | None = Query(None),
    skip: int = 0,
    limit: int = 100,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> list[SimulationResponse]:
    """Lists past and running simulation executions."""
    service = SimulationService(db)
    sims = service.list_simulations(
        workspace_id=workspace_id,
        project_id=project_id,
        status=status,
        skip=skip,
        limit=limit,
    )
    return [SimulationResponse.model_validate(s) for s in sims]


@router.post(
    "/trigger",
    response_model=SimulationResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Simulations"],
)
def trigger_simulation(
    data: SimulationCreate,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> SimulationResponse:
    """Triggers a controlled failure simulation within safe sandbox boundaries."""
    service = SimulationService(db)
    sim = service.trigger_simulation(workspace_id=workspace_id, data=data)
    return SimulationResponse.model_validate(sim)


@router.get("/{simulation_id}", response_model=SimulationResponse, tags=["Simulations"])
def get_simulation(
    simulation_id: str,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> SimulationResponse:
    """Retrieves simulation outcome telemetry and report."""
    service = SimulationService(db)
    sim = service.get_simulation(simulation_id=simulation_id, workspace_id=workspace_id)
    return SimulationResponse.model_validate(sim)
