from typing import Any

from app.core.config import settings
from app.core.exceptions import SimulationSafetyViolationError


class SimulationSafetyPolicy:
    """Enforces strict safety guardrails gating reliability test executions."""

    @classmethod
    def assert_simulation_permitted(
        cls,
        scenario_type: str,
        project_environment: str,
        parameters: dict[str, Any] | None = None,
    ) -> None:
        # 1. Global enablement flag check
        if not settings.SIMULATION_ENABLED:
            raise SimulationSafetyViolationError(
                "Simulations are currently disabled by default. "
                "To enable mock reliability simulations, set SIMULATION_ENABLED=true in backend environment."
            )

        # 2. Production environment safeguard
        if project_environment.lower() == "production":
            raise SimulationSafetyViolationError(
                "Safety policy violation: simulations cannot target projects with environment='production'."
            )

        # 3. External mutations restriction
        if settings.ALLOW_EXTERNAL_MUTATIONS:
            raise SimulationSafetyViolationError(
                "Configuration error: ALLOW_EXTERNAL_MUTATIONS must remain false to protect external infrastructure."
            )

        # 4. Duration limits
        params = parameters or {}
        duration = params.get("duration_seconds", 30)
        if duration > settings.SIMULATION_TIMEOUT_SECONDS:
            raise SimulationSafetyViolationError(
                f"Requested simulation duration ({duration}s) exceeds maximum timeout limit ({settings.SIMULATION_TIMEOUT_SECONDS}s)."
            )
