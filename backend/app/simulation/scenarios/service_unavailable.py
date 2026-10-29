from typing import Any

from app.simulation.base import BaseSimulationScenario


class ServiceUnavailableScenario(BaseSimulationScenario):
    scenario_type = "service_unavailable"
    description = "Simulates target microservice returning HTTP 503 Service Unavailable."
    expected_outcome = "Upstream circuit breaker trips to open state within 3 failed requests."

    def __init__(self):
        self._cancelled = False

    def execute(self, parameters: dict[str, Any]) -> dict[str, Any]:
        target_service = parameters.get("target_service", "payment-api")
        error_rate = parameters.get("error_rate", 1.0)

        # Deterministic simulation results
        telemetry = {
            "target_service": target_service,
            "simulated_status_code": 503,
            "requests_sent": 10,
            "failed_requests": 10,
            "circuit_breaker_state": "OPEN",
            "fallback_engaged": True,
            "error_rate": error_rate,
            "actual_outcome": "Circuit breaker opened and fallback responses returned to clients.",
        }
        return telemetry

    def cancel(self) -> None:
        self._cancelled = True
