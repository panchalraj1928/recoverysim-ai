import pytest

from app.core.exceptions import SimulationSafetyViolationError
from app.simulation.registry import ScenarioRegistry
from app.simulation.sandbox import SimulationSandbox


def test_sandbox_prevents_unregistered_scenarios():
    with pytest.raises(SimulationSafetyViolationError, match="not permitted"):
        ScenarioRegistry.get_scenario("rm_rf_root_scenario")


def test_sandbox_isolates_exceptions():
    def exploding_scenario():
        raise RuntimeError("Simulated crash inside sandbox")

    with pytest.raises(SimulationSafetyViolationError, match="Sandbox caught scenario fault"):
        SimulationSandbox.run_isolated(exploding_scenario)
