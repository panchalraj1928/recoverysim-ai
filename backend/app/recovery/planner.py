from app.core.constants import RecoveryPlanStatus
from app.recovery.recommendations import RecommendationEngine
from app.schemas.recovery import RecoveryAction, RecoveryPlan
from app.utils.ids import generate_recovery_id


class RecoveryPlanner:
    """Assembles recovery actions into a structured plan awaiting explicit human approval."""

    @staticmethod
    def create_plan(
        incident_id: str,
        severity: str,
        impact_summary: str | None = None,
        custom_actions: list[RecoveryAction] | None = None,
    ) -> RecoveryPlan:
        actions = custom_actions or RecommendationEngine.generate_recommendations(
            incident_id=incident_id,
            severity=severity,
            impact_summary=impact_summary,
        )

        return RecoveryPlan(
            plan_id=generate_recovery_id(),
            incident_id=incident_id,
            actions=actions,
            estimated_recovery_time_seconds=120,
            requires_human_approval=True,  # Mandatory human approval requirement
            status=RecoveryPlanStatus.PENDING_APPROVAL,
        )
