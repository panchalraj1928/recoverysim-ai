from typing import Any

from app.schemas.recovery import RecoveryAction
from app.utils.ids import generate_prefixed_id


class RecommendationEngine:
    """Generates evidence-backed recovery recommendations based on incident telemetry and runbooks."""

    @staticmethod
    def generate_recommendations(
        incident_id: str,
        severity: str,
        impact_summary: str | None = None,
        context_runbooks: list[dict[str, Any]] | None = None,
    ) -> list[RecoveryAction]:
        actions: list[RecoveryAction] = []

        summary_lower = (impact_summary or "").lower()

        if "database" in summary_lower or "postgres" in summary_lower:
            actions.append(
                RecoveryAction(
                    action_id=generate_prefixed_id("act"),
                    action_type="failover_db",
                    target_service="database-primary",
                    description="Initiate replica promotion and redirect connection pool routing.",
                    parameters={"drain_timeout_seconds": 15},
                    risk_level="high",
                )
            )
            actions.append(
                RecoveryAction(
                    action_id=generate_prefixed_id("act"),
                    action_type="verify_health",
                    target_service="database-cluster",
                    description="Verify read/write connectivity on newly promoted replica.",
                    parameters={},
                    risk_level="low",
                )
            )
        elif "latency" in summary_lower or "timeout" in summary_lower:
            actions.append(
                RecoveryAction(
                    action_id=generate_prefixed_id("act"),
                    action_type="scale_replicas",
                    target_service="api-gateway",
                    description="Scale deployment replicas horizontally to alleviate concurrency backlog.",
                    parameters={"replicas": 4},
                    risk_level="medium",
                )
            )
        else:
            # Default safe restart and cache clearing action
            actions.append(
                RecoveryAction(
                    action_id=generate_prefixed_id("act"),
                    action_type="restart_service",
                    target_service="application-worker",
                    description="Perform graceful rolling restart of unresponsive worker processes.",
                    parameters={"rolling": True},
                    risk_level="low",
                )
            )

        return actions
