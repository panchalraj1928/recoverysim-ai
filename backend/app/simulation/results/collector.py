from datetime import UTC, datetime
from typing import Any


class TelemetryCollector:
    """Collects and organizes raw telemetry during simulation executions."""

    def __init__(self, simulation_id: str):
        self.simulation_id = simulation_id
        self.started_at = datetime.now(UTC)
        self.telemetry: dict[str, Any] = {}

    def record(self, data: dict[str, Any]) -> None:
        self.telemetry.update(data)

    def finish(self) -> dict[str, Any]:
        completed_at = datetime.now(UTC)
        duration_s = (completed_at - self.started_at).total_seconds()
        return {
            "simulation_id": self.simulation_id,
            "started_at": self.started_at.isoformat(),
            "completed_at": completed_at.isoformat(),
            "duration_seconds": round(duration_s, 3),
            "telemetry": self.telemetry,
        }
