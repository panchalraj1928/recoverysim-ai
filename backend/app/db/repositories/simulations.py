from sqlalchemy.orm import Session

from app.models.simulation import Simulation


class SimulationRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, simulation_id: str, workspace_id: str) -> Simulation | None:
        return (
            self.db.query(Simulation)
            .filter(Simulation.id == simulation_id, Simulation.workspace_id == workspace_id)
            .first()
        )

    def list_by_workspace(
        self,
        workspace_id: str,
        project_id: str | None = None,
        status: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Simulation]:
        query = self.db.query(Simulation).filter(Simulation.workspace_id == workspace_id)
        if project_id:
            query = query.filter(Simulation.project_id == project_id)
        if status:
            query = query.filter(Simulation.status == status)
        return query.order_by(Simulation.created_at.desc()).offset(skip).limit(limit).all()

    def count_by_workspace(
        self,
        workspace_id: str,
        project_id: str | None = None,
        status: str | None = None,
    ) -> int:
        query = self.db.query(Simulation).filter(Simulation.workspace_id == workspace_id)
        if project_id:
            query = query.filter(Simulation.project_id == project_id)
        if status:
            query = query.filter(Simulation.status == status)
        return query.count()

    def create(self, simulation: Simulation) -> Simulation:
        self.db.add(simulation)
        self.db.commit()
        self.db.refresh(simulation)
        return simulation

    def update(self, simulation: Simulation) -> Simulation:
        self.db.commit()
        self.db.refresh(simulation)
        return simulation
