from typing import Any

from app.simulation.base import BaseSimulationScenario


class ResourceExhaustionScenario(BaseSimulationScenario):
    scenario_type = "resource_exhaustion"
    description = "Simulates memory/CPU saturation reaching 95% threshold in controlled test."
    expected_outcome = "OOM mitigation triggers horizontal pod autoscaler before crash."

    def __init__(self):
        self._cancelled = False

    def execute(self, parameters: dict[str, Any]) -> dict[str, Any]:
        target_resource = parameters.get("resource", "memory")
        telemetry = {
            "resource": target_resource,
            "peak_utilization_percent": 96.5,
            "hpa_triggered": True,
            "replica_scale_up": "from 2 to 6 pods",
            "actual_outcome": "HPA scaled replicas from 2 to 6; utilization dropped back to 42%.",
        }
        return telemetry

    def cancel(self) -> None:
        self._cancelled = True
