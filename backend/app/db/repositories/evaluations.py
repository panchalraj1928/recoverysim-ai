from sqlalchemy.orm import Session

from app.models.evaluation import Evaluation


class EvaluationRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_id(self, evaluation_id: str, workspace_id: str) -> Evaluation | None:
        return (
            self.db.query(Evaluation)
            .filter(Evaluation.id == evaluation_id, Evaluation.workspace_id == workspace_id)
            .first()
        )

    def list_by_workspace(
        self,
        workspace_id: str,
        simulation_id: str | None = None,
        incident_id: str | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> list[Evaluation]:
        query = self.db.query(Evaluation).filter(Evaluation.workspace_id == workspace_id)
        if simulation_id:
            query = query.filter(Evaluation.simulation_id == simulation_id)
        if incident_id:
            query = query.filter(Evaluation.incident_id == incident_id)
        return query.order_by(Evaluation.created_at.desc()).offset(skip).limit(limit).all()

    def create(self, evaluation: Evaluation) -> Evaluation:
        self.db.add(evaluation)
        self.db.commit()
        self.db.refresh(evaluation)
        return evaluation
