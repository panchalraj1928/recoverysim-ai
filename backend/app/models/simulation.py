from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db.base import Base
from app.utils.ids import generate_simulation_id

if TYPE_CHECKING:
    from app.models.evaluation import Evaluation
    from app.models.project import Project
    from app.models.workspace import Workspace


class Simulation(Base):
    __tablename__ = "simulations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=generate_simulation_id)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False
    )
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False
    )
    scenario_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    parameters: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=dict, nullable=True)
    results: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=dict, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    workspace: Mapped["Workspace"] = relationship("Workspace", back_populates="simulations")
    project: Mapped["Project"] = relationship("Project", back_populates="simulations")
    evaluations: Mapped[list["Evaluation"]] = relationship(
        "Evaluation", back_populates="simulation", cascade="all, delete-orphan"
    )
