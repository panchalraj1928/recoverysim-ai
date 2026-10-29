from typing import Any

from app.simulation.base import BaseSimulationScenario


class DatabaseUnavailableScenario(BaseSimulationScenario):
    scenario_type = "database_unavailable"
    description = "Simulates sudden loss of primary database connectivity."
    expected_outcome = (
        "Read-only replica failover triggered; writes safely queued or rejected gracefully."
    )

    def __init__(self):
        self._cancelled = False

    def execute(self, parameters: dict[str, Any]) -> dict[str, Any]:
        telemetry = {
            "database_cluster": "postgres-primary",
            "connection_pool_dropped": True,
            "read_replica_routed": True,
            "queued_write_operations": 14,
            "actual_outcome": "Primary database marked offline; replica promoted and alerts dispatched.",
        }
        return telemetry

    def cancel(self) -> None:
        self._cancelled = True
