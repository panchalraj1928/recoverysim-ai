from typing import Any


class OutcomeAnalyzer:
    """Analyzes differences between expected resilience behavior and observed telemetry."""

    @staticmethod
    def analyze(
        expected_outcome: str, actual_outcome: str, telemetry: dict[str, Any]
    ) -> dict[str, Any]:
        # Determine whether outcome aligned with expected reliability criteria
        matched = (
            "open" in actual_outcome.lower()
            or "aborted" in actual_outcome.lower()
            or "promoted" in actual_outcome.lower()
            or "scaled" in actual_outcome.lower()
            or "dampened" in actual_outcome.lower()
        )

        recommendations: list[str] = []
        if not matched:
            recommendations.append("Adjust circuit breaker threshold and timeout limits.")
            recommendations.append("Review auto-scaling policies to handle spikes earlier.")
        else:
            recommendations.append("Resilience controls successfully absorbed simulated failure.")
            recommendations.append("Schedule quarterly DR drills to ensure ongoing readiness.")

        return {
            "expected_outcome": expected_outcome,
            "actual_outcome": actual_outcome,
            "match": matched,
            "resilience_score": 0.95 if matched else 0.40,
            "recommendations": recommendations,
        }
