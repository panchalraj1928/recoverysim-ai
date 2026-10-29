from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.db.session import get_db
from app.dependencies import get_current_workspace_id, require_role
from app.models.user import User
from app.schemas.evaluation import EvaluationCreate, EvaluationResponse
from app.services.evaluation_service import EvaluationService

router = APIRouter()


@router.get("/", response_model=list[EvaluationResponse], tags=["Evaluations"])
def list_evaluations(
    simulation_id: str | None = Query(None),
    incident_id: str | None = Query(None),
    skip: int = 0,
    limit: int = 100,
    workspace_id: str = Depends(get_current_workspace_id),
    db: Session = Depends(get_db),
) -> list[EvaluationResponse]:
    """Lists evaluations (RAG quality, simulation outcome, recovery verification)."""
    service = EvaluationService(db)
    evals = service.list_evaluations(
        workspace_id=workspace_id,
        simulation_id=simulation_id,
        incident_id=incident_id,
        skip=skip,
        limit=limit,
    )
    return [EvaluationResponse.model_validate(e) for e in evals]


@router.post(
    "/",
    response_model=EvaluationResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Evaluations"],
)
def record_evaluation(
    data: EvaluationCreate,
    workspace_id: str = Depends(get_current_workspace_id),
    current_user: User = Depends(require_role(UserRole.ENGINEER)),
    db: Session = Depends(get_db),
) -> EvaluationResponse:
    """Manually records an evaluation outcome or test score."""
    service = EvaluationService(db)
    ev = service.record_evaluation(workspace_id=workspace_id, data=data)
    return EvaluationResponse.model_validate(ev)
