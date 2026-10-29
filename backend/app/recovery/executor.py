from datetime import UTC, datetime
from typing import Any

from app.recovery.approval import ApprovalWorkflow
from app.schemas.recovery import RecoveryAction, RecoveryPlan
from app.utils.ids import generate_prefixed_id


class RecoveryExecutor:
    """Safely executes authorized disaster recovery actions using dry-run or mock adapters."""

    @classmethod
    def execute_plan(
        cls,
        plan: RecoveryPlan,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        # Enforce human approval
        ApprovalWorkflow.assert_authorized(plan)

        executed_actions: list[dict[str, Any]] = []

        for action in plan.actions:
            result = cls._execute_action(action, dry_run=dry_run)
            executed_actions.append(result)

        return {
            "execution_id": generate_prefixed_id("exec"),
            "incident_id": plan.incident_id,
            "status": "completed",
            "dry_run": dry_run,
            "executed_actions": executed_actions,
            "completed_at": datetime.now(UTC),
        }

    @staticmethod
    def _execute_action(action: RecoveryAction, dry_run: bool) -> dict[str, Any]:
        return {
            "action_id": action.action_id,
            "action_type": action.action_type,
            "target_service": action.target_service,
            "status": "dry_run_success" if dry_run else "executed_success",
            "message": f"Action {action.action_type} on {action.target_service} completed safely.",
            "executed_at": datetime.now(UTC).isoformat(),
        }
