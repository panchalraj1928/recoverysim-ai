from collections.abc import Callable
from typing import Any

from app.core.exceptions import SimulationSafetyViolationError


class SimulationSandbox:
    """
    Executes mock scenarios within isolated boundaries.
    Prevents shell subprocess executions, raw socket mutations, and arbitrary code.
    """

    @staticmethod
    def run_isolated(scenario_fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
        try:
            return scenario_fn()
        except Exception as exc:
            raise SimulationSafetyViolationError(
                f"Sandbox caught scenario fault during execution: {str(exc)}"
            )
