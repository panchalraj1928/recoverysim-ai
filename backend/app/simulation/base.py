from abc import ABC, abstractmethod
from typing import Any


class BaseSimulationScenario(ABC):
    """Abstract base class defining contract for controlled reliability simulations."""

    scenario_type: str
    description: str
    expected_outcome: str

    @abstractmethod
    def execute(self, parameters: dict[str, Any]) -> dict[str, Any]:
        """Executes the simulation deterministically and returns telemetry."""
        pass

    @abstractmethod
    def cancel(self) -> None:
        """Handles graceful cancellation and cleanup."""
        pass
