from app.core.exceptions import SimulationSafetyViolationError
from app.simulation.base import BaseSimulationScenario
from app.simulation.scenarios.database_unavailable import DatabaseUnavailableScenario
from app.simulation.scenarios.dependency_timeout import DependencyTimeoutScenario
from app.simulation.scenarios.high_latency import HighLatencyScenario
from app.simulation.scenarios.resource_exhaustion import ResourceExhaustionScenario
from app.simulation.scenarios.service_unavailable import ServiceUnavailableScenario


class ScenarioRegistry:
    """Explicit allowlist registry of permitted simulation scenarios."""

    _SCENARIOS: dict[str, type[BaseSimulationScenario]] = {
        "service_unavailable": ServiceUnavailableScenario,
        "dependency_timeout": DependencyTimeoutScenario,
        "database_unavailable": DatabaseUnavailableScenario,
        "high_latency": HighLatencyScenario,
        "resource_exhaustion": ResourceExhaustionScenario,
    }

    @classmethod
    def get_scenario(cls, scenario_type: str) -> BaseSimulationScenario:
        normalized = scenario_type.lower()
        scenario_cls = cls._SCENARIOS.get(normalized)
        if not scenario_cls:
            allowed = list(cls._SCENARIOS.keys())
            raise SimulationSafetyViolationError(
                f"Scenario type '{scenario_type}' is not permitted. Allowed scenarios: {allowed}"
            )
        return scenario_cls()

    @classmethod
    def list_available_scenarios(cls) -> list[dict[str, str]]:
        return [
            {
                "scenario_type": s_type,
                "description": s_cls.description,
                "expected_outcome": s_cls.expected_outcome,
            }
            for s_type, s_cls in cls._SCENARIOS.items()
        ]
