import pytest

from app.core.exceptions import SimulationSafetyViolationError
from app.simulation.policies import SimulationSafetyPolicy


def test_simulation_policy_blocks_production():
    with pytest.raises(
        SimulationSafetyViolationError, match="cannot target projects with environment='production'"
    ):
        SimulationSafetyPolicy.assert_simulation_permitted(
            scenario_type="service_unavailable",
            project_environment="production",
        )


def test_simulation_policy_blocks_excessive_timeout():
    with pytest.raises(SimulationSafetyViolationError, match="exceeds maximum timeout"):
        SimulationSafetyPolicy.assert_simulation_permitted(
            scenario_type="service_unavailable",
            project_environment="staging",
            parameters={"duration_seconds": 9999},
        )


def test_simulation_policy_allows_safe_staging_execution():
    # Should not raise exception
    SimulationSafetyPolicy.assert_simulation_permitted(
        scenario_type="service_unavailable",
        project_environment="staging",
        parameters={"duration_seconds": 15},
    )
