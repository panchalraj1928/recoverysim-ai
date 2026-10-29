from typing import Any

from app.schemas.simulation import SimulationReportResponse


class ReportGenerator:
    """Formats simulation outcome analysis into structured report objects."""

    @staticmethod
    def generate_report(
        simulation_id: str,
        scenario_type: str,
        status: str,
        collected: dict[str, Any],
        analysis: dict[str, Any],
    ) -> SimulationReportResponse:
        return SimulationReportResponse(
            simulation_id=simulation_id,
            scenario_type=scenario_type,
            status=status,
            duration_seconds=collected.get("duration_seconds", 0.0),
            expected_outcome=analysis.get("expected_outcome", ""),
            actual_outcome=analysis.get("actual_outcome", ""),
            match=analysis.get("match", False),
            metrics=collected.get("telemetry", {}),
            recommendations=analysis.get("recommendations", []),
        )
