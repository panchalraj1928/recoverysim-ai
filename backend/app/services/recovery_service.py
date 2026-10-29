from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.constants import RecoveryPlanStatus
from app.core.exceptions import ResourceNotFoundError
from app.db.repositories.incidents import IncidentRepository
from app.models.incident import Incident
from app.recovery.approval import ApprovalWorkflow
from app.recovery.executor import RecoveryExecutor
from app.recovery.planner import RecoveryPlanner
from app.recovery.rollback import RecoveryRollbackManager
from app.recovery.verification import RecoveryVerifier
from app.schemas.recovery import (
    RecoveryApprovalRequest,
    RecoveryExecutionResponse,
    RecoveryPlan,
    RecoveryRollbackRequest,
)


class RecoveryService:
    def __init__(self, db: Session):
        self.db = db
        self.incident_repo = IncidentRepository(db)

    def generate_plan(self, incident_id: str, workspace_id: str) -> RecoveryPlan:
        inc = self.incident_repo.get_by_id(incident_id, workspace_id)
        if not inc:
            raise ResourceNotFoundError("Incident", incident_id)

        plan = RecoveryPlanner.create_plan(
            incident_id=inc.id,
            severity=inc.severity,
            impact_summary=inc.impact_summary,
        )
        inc.recovery_plan = plan.model_dump()
        inc.approval_status = RecoveryPlanStatus.PENDING_APPROVAL.value
        self.incident_repo.update(inc)
        return plan

    def approve_plan(
        self,
        incident_id: str,
        workspace_id: str,
        request: RecoveryApprovalRequest,
        user_id: str,
    ) -> Incident:
        inc = self.incident_repo.get_by_id(incident_id, workspace_id)
        if not inc or not inc.recovery_plan:
            raise ResourceNotFoundError("Incident recovery plan", incident_id)

        plan = RecoveryPlan(**inc.recovery_plan)
        updated_plan = ApprovalWorkflow.process_approval(
            plan=plan,
            request=request,
            authorized_by_user_id=user_id,
        )

        inc.recovery_plan = updated_plan.model_dump()
        inc.approval_status = updated_plan.status.value
        inc.approved_by = user_id if request.approve else None
        inc.approved_at = datetime.now(UTC) if request.approve else None
        return self.incident_repo.update(inc)

    def execute_plan(
        self,
        incident_id: str,
        workspace_id: str,
        dry_run: bool = True,
    ) -> RecoveryExecutionResponse:
        inc = self.incident_repo.get_by_id(incident_id, workspace_id)
        if not inc or not inc.recovery_plan:
            raise ResourceNotFoundError("Incident recovery plan", incident_id)

        plan = RecoveryPlan(**inc.recovery_plan)
        exec_result = RecoveryExecutor.execute_plan(plan, dry_run=dry_run)
        verif_result = RecoveryVerifier.verify_recovery(exec_result)

        inc.approval_status = (
            RecoveryPlanStatus.VERIFIED.value
            if verif_result["verified_restored"]
            else RecoveryPlanStatus.FAILED.value
        )
        if verif_result["verified_restored"]:
            inc.status = "resolved"
        self.incident_repo.update(inc)

        return RecoveryExecutionResponse(
            execution_id=exec_result["execution_id"],
            incident_id=incident_id,
            status=exec_result["status"],
            executed_actions=exec_result["executed_actions"],
            verified_restored=verif_result["verified_restored"],
            verification_details=verif_result["verification_details"],
            completed_at=exec_result["completed_at"],
        )

    def rollback_plan(
        self,
        incident_id: str,
        workspace_id: str,
        request: RecoveryRollbackRequest,
    ) -> dict[str, Any]:
        inc = self.incident_repo.get_by_id(incident_id, workspace_id)
        if not inc:
            raise ResourceNotFoundError("Incident", incident_id)

        rollback_res = RecoveryRollbackManager.execute_rollback(
            execution_id=request.execution_id,
            reason=request.reason,
        )
        inc.approval_status = RecoveryPlanStatus.ROLLED_BACK.value
        self.incident_repo.update(inc)
        return rollback_res
