from typing import Any

from app.simulation.base import BaseSimulationScenario


class DependencyTimeoutScenario(BaseSimulationScenario):
    scenario_type = "dependency_timeout"
    description = "Simulates downstream dependency stalling with request timeouts."
    expected_outcome = (
        "Client requests abort at 2000ms threshold without exhausting worker thread pool."
    )

    def __init__(self):
        self._cancelled = False

    def execute(self, parameters: dict[str, Any]) -> dict[str, Any]:
        dependency_name = parameters.get("dependency", "auth-provider")
        configured_timeout_ms = parameters.get("timeout_ms", 2000)

        telemetry = {
            "dependency": dependency_name,
            "timeout_threshold_ms": configured_timeout_ms,
            "requests_timed_out": 8,
            "worker_thread_exhaustion_prevented": True,
            "retry_attempts": 2,
            "actual_outcome": "Client requests aborted at 2000ms timeout threshold with exponential backoff.",
        }
        return telemetry

    def cancel(self) -> None:
        self._cancelled = True
