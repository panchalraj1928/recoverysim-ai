from typing import Any

from app.simulation.base import BaseSimulationScenario


class HighLatencyScenario(BaseSimulationScenario):
    scenario_type = "high_latency"
    description = "Injects artificial network latency spikes (e.g. 1500ms p99)."
    expected_outcome = "Auto-scaling or load-shedding dampens p99 latency spike."

    def __init__(self):
        self._cancelled = False

    def execute(self, parameters: dict[str, Any]) -> dict[str, Any]:
        injected_latency_ms = parameters.get("latency_ms", 1500)
        telemetry = {
            "injected_latency_ms": injected_latency_ms,
            "measured_p50_ms": 250,
            "measured_p99_ms": injected_latency_ms + 120,
            "load_shedding_rate": 0.05,
            "actual_outcome": "High latency degraded p99; rate limiter shed 5% non-critical requests.",
        }
        return telemetry

    def cancel(self) -> None:
        self._cancelled = True
