from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.exceptions import ResourceNotFoundError
from app.db.repositories.evaluations import EvaluationRepository
from app.db.repositories.projects import ProjectRepository
from app.db.repositories.simulations import SimulationRepository
from app.models.evaluation import Evaluation
from app.models.simulation import Simulation
from app.schemas.simulation import SimulationCreate
from app.simulation.engine import SimulationEngine


class SimulationService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = SimulationRepository(db)
        self.project_repo = ProjectRepository(db)
        self.eval_repo = EvaluationRepository(db)

    def get_simulation(self, simulation_id: str, workspace_id: str) -> Simulation:
        sim = self.repo.get_by_id(simulation_id, workspace_id)
        if not sim:
            raise ResourceNotFoundError("Simulation", simulation_id)
        return sim

    def list_simulations(
        self,
        workspace_id: str,
        project_id: str | None = None,
        status: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Simulation]:
        return self.repo.list_by_workspace(
            workspace_id=workspace_id,
            project_id=project_id,
            status=status,
            skip=skip,
            limit=limit,
        )

    def trigger_simulation(self, workspace_id: str, data: SimulationCreate) -> Simulation:
        # Verify project belongs to workspace
        prj = self.project_repo.get_by_id(data.project_id, workspace_id)
        if not prj:
            raise ResourceNotFoundError("Project", data.project_id)

        sim = Simulation(
            workspace_id=workspace_id,
            project_id=data.project_id,
            scenario_type=data.scenario_type.value,
            status="running",
            parameters=data.parameters or {},
            started_at=datetime.now(UTC),
        )
        sim = self.repo.create(sim)

        try:
            # Run simulation via engine
            result = SimulationEngine.run_simulation(
                simulation_id=sim.id,
                scenario_type=sim.scenario_type,
                project_environment=prj.environment,
                parameters=sim.parameters,
            )
            sim.status = "completed"
            sim.results = result
            sim.completed_at = datetime.now(UTC)
            sim = self.repo.update(sim)

            # Record evaluation entry
            eval_entry = Evaluation(
                workspace_id=workspace_id,
                simulation_id=sim.id,
                evaluation_type="simulation_resilience",
                score=result.get("analysis", {}).get("resilience_score", 0.9),
                metrics=result.get("telemetry", {}),
                findings=result.get("analysis", {}).get("recommendations", []),
            )
            self.eval_repo.create(eval_entry)

        except Exception as exc:
            sim.status = "failed"
            sim.results = {"error": str(exc)}
            sim.completed_at = datetime.now(UTC)
            sim = self.repo.update(sim)
            raise

        return sim
