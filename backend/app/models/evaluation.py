from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import Float, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db.base import Base
from app.utils.ids import generate_evaluation_id

if TYPE_CHECKING:
    from app.models.incident import Incident
    from app.models.simulation import Simulation
    from app.models.workspace import Workspace


class Evaluation(Base):
    __tablename__ = "evaluations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_evaluation_id)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    simulation_id: Mapped[str | None] = mapped_column(
        ForeignKey("simulations.id", ondelete="SET NULL"), index=True, nullable=True
    )
    incident_id: Mapped[str | None] = mapped_column(
        ForeignKey("incidents.id", ondelete="SET NULL"), index=True, nullable=True
    )
    evaluation_type: Mapped[str] = mapped_column(String(64), nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=dict, nullable=True)
    findings: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, default=list, nullable=True)

    # Relationships
    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="evaluations")
    simulation: Mapped[Optional["Simulation"]] = relationship(
        "Simulation", back_populates="evaluations"
    )
    incident: Mapped[Optional["Incident"]] = relationship("Incident", back_populates="evaluations")
