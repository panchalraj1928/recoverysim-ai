import pytest

from app.core.constants import RecoveryPlanStatus
from app.core.exceptions import RecoveryActionDeniedError
from app.recovery.approval import ApprovalWorkflow
from app.recovery.planner import RecoveryPlanner
from app.schemas.recovery import RecoveryApprovalRequest


def test_recovery_planner_requires_approval():
    plan = RecoveryPlanner.create_plan(
        incident_id="inc_001",
        severity="critical",
        impact_summary="Primary database offline",
    )

    assert plan.requires_human_approval is True
    assert plan.status == RecoveryPlanStatus.PENDING_APPROVAL
    assert len(plan.actions) > 0

    # Assert unauthorized execution is blocked
    with pytest.raises(RecoveryActionDeniedError):
        ApprovalWorkflow.assert_authorized(plan)


def test_recovery_plan_approval_workflow():
    plan = RecoveryPlanner.create_plan(
        incident_id="inc_002",
        severity="high",
        impact_summary="Latency spike on API gateway",
    )

    request = RecoveryApprovalRequest(
        incident_id="inc_002", approve=True, reasoning="Approved for testing"
    )
    approved_plan = ApprovalWorkflow.process_approval(
        plan, request, authorized_by_user_id="usr_admin"
    )

    assert approved_plan.status == RecoveryPlanStatus.APPROVED
    # Should not raise
    ApprovalWorkflow.assert_authorized(approved_plan)
