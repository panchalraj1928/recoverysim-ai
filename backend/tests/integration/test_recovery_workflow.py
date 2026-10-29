from sqlalchemy.orm import Session

from app.models.incident import Incident
from app.models.workspace import Workspace
from app.schemas.recovery import RecoveryApprovalRequest
from app.services.recovery_service import RecoveryService


def test_full_recovery_workflow_lifecycle(db_session: Session):
    ws = Workspace(name="Recovery WS", slug="recovery-ws")
    db_session.add(ws)
    db_session.commit()

    inc = Incident(
        workspace_id=ws.id,
        project_id="prj_test",
        title="Payment Service Down",
        severity="critical",
        status="open",
        impact_summary="Payment microservice latency 5000ms",
        approval_status="pending_approval",
    )
    db_session.add(inc)
    db_session.commit()

    service = RecoveryService(db_session)

    # 1. Generate plan
    plan = service.generate_plan(incident_id=inc.id, workspace_id=ws.id)
    assert len(plan.actions) > 0
    assert plan.requires_human_approval is True

    # 2. Approve plan
    approval_req = RecoveryApprovalRequest(
        incident_id=inc.id, approve=True, reasoning="Approved for testing"
    )
    approved_inc = service.approve_plan(
        incident_id=inc.id,
        workspace_id=ws.id,
        request=approval_req,
        user_id="usr_tester",
    )
    assert approved_inc.approval_status == "approved"

    # 3. Execute plan
    exec_resp = service.execute_plan(incident_id=inc.id, workspace_id=ws.id, dry_run=True)
    assert exec_resp.status == "completed"
    assert exec_resp.verified_restored is True
