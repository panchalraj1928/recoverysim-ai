from typing import Any

from app.core.exceptions import SimulationExecutionError
from app.simulation.policies import SimulationSafetyPolicy
from app.simulation.registry import ScenarioRegistry
from app.simulation.results.analyzer import OutcomeAnalyzer
from app.simulation.results.collector import TelemetryCollector
from app.simulation.results.report import ReportGenerator
from app.simulation.sandbox import SimulationSandbox


class SimulationEngine:
    """Core simulation orchestrator validating safety, sandboxing execution, and reporting."""

    @classmethod
    def run_simulation(
        cls,
        simulation_id: str,
        scenario_type: str,
        project_environment: str,
        parameters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        params = parameters or {}

        # 1. Enforce safety policy
        SimulationSafetyPolicy.assert_simulation_permitted(
            scenario_type=scenario_type,
            project_environment=project_environment,
            parameters=params,
        )

        # 2. Retrieve scenario instance from registry
        scenario = ScenarioRegistry.get_scenario(scenario_type)

        # 3. Start telemetry collector
        collector = TelemetryCollector(simulation_id=simulation_id)

        # 4. Execute inside sandbox
        try:
            telemetry = SimulationSandbox.run_isolated(lambda: scenario.execute(params))
            collector.record(telemetry)
        except Exception as exc:
            raise SimulationExecutionError(f"Simulation execution failed: {str(exc)}")

        # 5. Finish collection and analyze
        collected_data = collector.finish()
        actual_outcome = telemetry.get("actual_outcome", "Simulation completed.")
        analysis = OutcomeAnalyzer.analyze(
            expected_outcome=scenario.expected_outcome,
            actual_outcome=actual_outcome,
            telemetry=telemetry,
        )

        report = ReportGenerator.generate_report(
            simulation_id=simulation_id,
            scenario_type=scenario_type,
            status="completed",
            collected=collected_data,
            analysis=analysis,
        )

        return {
            "status": "completed",
            "telemetry": collected_data,
            "analysis": analysis,
            "report": report.model_dump(),
        }
