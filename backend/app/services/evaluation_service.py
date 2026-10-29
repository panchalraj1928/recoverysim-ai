from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError
from app.db.repositories.evaluations import EvaluationRepository
from app.db.repositories.incidents import IncidentRepository
from app.db.repositories.simulations import SimulationRepository
from app.models.evaluation import Evaluation
from app.schemas.evaluation import EvaluationCreate


class EvaluationService:
    def __init__(self, db: Session):
        self.repo = EvaluationRepository(db)
        self.sim_repo = SimulationRepository(db)
        self.inc_repo = IncidentRepository(db)

    def get_evaluation(self, evaluation_id: str, workspace_id: str) -> Evaluation:
        ev = self.repo.get_by_id(evaluation_id, workspace_id)
        if not ev:
            raise ResourceNotFoundError("Evaluation", evaluation_id)
        return ev

    def list_evaluations(
        self,
        workspace_id: str,
        simulation_id: str | None = None,
        incident_id: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Evaluation]:
        return self.repo.list_by_workspace(
            workspace_id=workspace_id,
            simulation_id=simulation_id,
            incident_id=incident_id,
            skip=skip,
            limit=limit,
        )

    def record_evaluation(self, workspace_id: str, data: EvaluationCreate) -> Evaluation:
        if data.simulation_id:
            sim = self.sim_repo.get_by_id(data.simulation_id, workspace_id)
            if not sim:
                raise ResourceNotFoundError("Simulation", data.simulation_id)

        if data.incident_id:
            inc = self.inc_repo.get_by_id(data.incident_id, workspace_id)
            if not inc:
                raise ResourceNotFoundError("Incident", data.incident_id)

        ev = Evaluation(
            workspace_id=workspace_id,
            simulation_id=data.simulation_id,
            incident_id=data.incident_id,
            evaluation_type=data.evaluation_type,
            score=data.score,
            metrics=data.metrics,
            findings=data.findings,
        )
        return self.repo.create(ev)
