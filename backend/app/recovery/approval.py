from app.core.constants import RecoveryPlanStatus
from app.core.exceptions import RecoveryActionDeniedError
from app.schemas.recovery import RecoveryApprovalRequest, RecoveryPlan


class ApprovalWorkflow:
    """Manages human-in-the-loop authorization gates for disaster recovery actions."""

    @staticmethod
    def process_approval(
        plan: RecoveryPlan,
        request: RecoveryApprovalRequest,
        authorized_by_user_id: str,
    ) -> RecoveryPlan:
        if not request.approve:
            plan.status = RecoveryPlanStatus.REJECTED
            return plan

        plan.status = RecoveryPlanStatus.APPROVED
        return plan

    @staticmethod
    def assert_authorized(plan: RecoveryPlan) -> None:
        """Ensures that the plan has attained explicit human approval before execution."""
        if plan.status != RecoveryPlanStatus.APPROVED:
            raise RecoveryActionDeniedError(
                f"Execution denied: recovery plan '{plan.plan_id}' is in status '{plan.status.value}'. "
                f"Explicit human authorization is required before executing recovery actions."
            )
