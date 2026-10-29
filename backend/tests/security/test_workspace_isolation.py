from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.incident import Incident
from app.models.project import Project
from app.models.runbook import Runbook
from app.models.service import Service
from app.models.simulation import Simulation
from app.models.user import User
from app.models.workspace import Workspace


def test_cross_workspace_project_access_prevented(client: TestClient, db_session: Session):
    # Workspace A
    ws_a = Workspace(name="Workspace A", slug="ws-a")
    db_session.add(ws_a)
    db_session.commit()

    user_a = User(
        workspace_id=ws_a.id,
        email="user_a@test.com",
        hashed_password=hash_password("password"),
        role="engineer",
    )
    db_session.add(user_a)
    db_session.commit()

    # Workspace B
    ws_b = Workspace(name="Workspace B", slug="ws-b")
    db_session.add(ws_b)
    db_session.commit()

    prj_b = Project(
        workspace_id=ws_b.id, name="Secret Project B", slug="secret-b", environment="staging"
    )
    db_session.add(prj_b)
    db_session.commit()

    token_a = create_access_token(subject=user_a.id, workspace_id=ws_a.id, role="engineer")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # User A attempts to access, update, and delete Project B
    resp_get = client.get(f"/api/v1/projects/{prj_b.id}", headers=headers_a)
    assert resp_get.status_code == 404

    resp_patch = client.patch(
        f"/api/v1/projects/{prj_b.id}", json={"name": "Hacked"}, headers=headers_a
    )
    assert resp_patch.status_code == 404

    resp_del = client.delete(f"/api/v1/projects/{prj_b.id}", headers=headers_a)
    assert resp_del.status_code == 404


def test_cross_workspace_service_access_prevented(client: TestClient, db_session: Session):
    ws_a = Workspace(name="WS A Service", slug="ws-a-svc")
    ws_b = Workspace(name="WS B Service", slug="ws-b-svc")
    db_session.add_all([ws_a, ws_b])
    db_session.commit()

    user_a = User(
        workspace_id=ws_a.id,
        email="eng_a_svc@test.com",
        hashed_password=hash_password("password"),
        role="engineer",
    )
    prj_b = Project(workspace_id=ws_b.id, name="Project B", slug="proj-b-svc")
    db_session.add_all([user_a, prj_b])
    db_session.commit()

    svc_b = Service(
        workspace_id=ws_b.id,
        project_id=prj_b.id,
        name="Internal Payment Gateway",
        service_type="api",
        criticality="tier_1",
    )
    db_session.add(svc_b)
    db_session.commit()

    token_a = create_access_token(subject=user_a.id, workspace_id=ws_a.id, role="engineer")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # User A cannot read, update, or delete Service B
    assert client.get(f"/api/v1/services/{svc_b.id}", headers=headers_a).status_code == 404
    assert (
        client.patch(
            f"/api/v1/services/{svc_b.id}", json={"name": "Modified"}, headers=headers_a
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/services/{svc_b.id}", headers=headers_a).status_code == 404


def test_cross_workspace_document_access_prevented(client: TestClient, db_session: Session):
    ws_a = Workspace(name="WS A Doc", slug="ws-a-doc")
    ws_b = Workspace(name="WS B Doc", slug="ws-b-doc")
    db_session.add_all([ws_a, ws_b])
    db_session.commit()

    user_a = User(
        workspace_id=ws_a.id,
        email="eng_a_doc@test.com",
        hashed_password=hash_password("password"),
        role="engineer",
    )
    doc_b = Document(
        workspace_id=ws_b.id,
        title="Classified B Runbook",
        filename="secret.md",
        file_type=".md",
        checksum_sha256="abc1234567890",
        file_size_bytes=100,
    )
    db_session.add_all([user_a, doc_b])
    db_session.commit()

    chunk_b = DocumentChunk(
        document_id=doc_b.id,
        workspace_id=ws_b.id,
        chunk_index=0,
        content="Secret credentials for workspace B",
    )
    db_session.add(chunk_b)
    db_session.commit()

    token_a = create_access_token(subject=user_a.id, workspace_id=ws_a.id, role="engineer")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # User A cannot read or delete Document B
    assert client.get(f"/api/v1/documents/{doc_b.id}", headers=headers_a).status_code == 404
    assert client.delete(f"/api/v1/documents/{doc_b.id}", headers=headers_a).status_code == 404


def test_cross_workspace_simulation_and_incident_prevented(client: TestClient, db_session: Session):
    ws_a = Workspace(name="WS A Sim", slug="ws-a-sim")
    ws_b = Workspace(name="WS B Sim", slug="ws-b-sim")
    db_session.add_all([ws_a, ws_b])
    db_session.commit()

    user_a = User(
        workspace_id=ws_a.id,
        email="eng_a_sim@test.com",
        hashed_password=hash_password("password"),
        role="engineer",
    )
    prj_b = Project(workspace_id=ws_b.id, name="Project B Sim", slug="proj-b-sim")
    db_session.add_all([user_a, prj_b])
    db_session.commit()

    sim_b = Simulation(
        workspace_id=ws_b.id,
        project_id=prj_b.id,
        scenario_type="service_unavailable",
        status="completed",
    )
    inc_b = Incident(
        workspace_id=ws_b.id,
        project_id=prj_b.id,
        title="Outage in Workspace B",
        severity="critical",
    )
    db_session.add_all([sim_b, inc_b])
    db_session.commit()

    token_a = create_access_token(subject=user_a.id, workspace_id=ws_a.id, role="engineer")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # User A cannot read simulation or incident in Workspace B
    assert client.get(f"/api/v1/simulations/{sim_b.id}", headers=headers_a).status_code == 404
    assert client.get(f"/api/v1/incidents/{inc_b.id}", headers=headers_a).status_code == 404

    # User A cannot trigger simulation on Workspace B's project (IDOR injection attempt)
    resp_trigger = client.post(
        "/api/v1/simulations/trigger",
        json={"project_id": prj_b.id, "scenario_type": "service_unavailable"},
        headers=headers_a,
    )
    assert resp_trigger.status_code == 404

    # User A cannot approve recovery on Workspace B's incident
    resp_approve = client.post(
        f"/api/v1/recovery/{inc_b.id}/approve",
        json={
            "incident_id": inc_b.id,
            "approve": True,
            "reasoning": "Unauthorized approval attempt",
        },
        headers=headers_a,
    )
    assert resp_approve.status_code == 404


def test_cross_workspace_evaluation_cross_referencing_prevented(
    client: TestClient, db_session: Session
):
    ws_a = Workspace(name="WS A Eval", slug="ws-a-eval")
    ws_b = Workspace(name="WS B Eval", slug="ws-b-eval")
    db_session.add_all([ws_a, ws_b])
    db_session.commit()

    user_a = User(
        workspace_id=ws_a.id,
        email="eng_a_eval@test.com",
        hashed_password=hash_password("password"),
        role="engineer",
    )
    prj_b = Project(workspace_id=ws_b.id, name="Project B Eval", slug="proj-b-eval")
    db_session.add_all([user_a, prj_b])
    db_session.commit()

    sim_b = Simulation(
        workspace_id=ws_b.id,
        project_id=prj_b.id,
        scenario_type="high_latency",
        status="completed",
    )
    db_session.add(sim_b)
    db_session.commit()

    token_a = create_access_token(subject=user_a.id, workspace_id=ws_a.id, role="engineer")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # User A tries to record an evaluation in Workspace A that references Workspace B's simulation ID (IDOR)
    resp_eval = client.post(
        "/api/v1/evaluations/",
        json={
            "simulation_id": sim_b.id,
            "evaluation_type": "simulation_outcome",
            "score": 0.85,
        },
        headers=headers_a,
    )
    # Must reject with 404 ResourceNotFoundError
    assert resp_eval.status_code == 404


def test_cross_workspace_runbooks_prevented(client: TestClient, db_session: Session):
    ws_a = Workspace(name="WS A Rbk", slug="ws-a-rbk")
    ws_b = Workspace(name="WS B Rbk", slug="ws-b-rbk")
    db_session.add_all([ws_a, ws_b])
    db_session.commit()

    user_a = User(
        workspace_id=ws_a.id,
        email="eng_a_rbk@test.com",
        hashed_password=hash_password("password"),
        role="engineer",
    )
    rbk_b = Runbook(
        workspace_id=ws_b.id,
        title="Workspace B Failover Procedure",
        steps=[{"step": 1, "action": "stop_db"}],
    )
    db_session.add_all([user_a, rbk_b])
    db_session.commit()

    token_a = create_access_token(subject=user_a.id, workspace_id=ws_a.id, role="engineer")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    assert client.get(f"/api/v1/runbooks/{rbk_b.id}", headers=headers_a).status_code == 404
    assert (
        client.patch(
            f"/api/v1/runbooks/{rbk_b.id}", json={"title": "Hacked"}, headers=headers_a
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/runbooks/{rbk_b.id}", headers=headers_a).status_code == 404


def test_cross_workspace_audit_logs_isolation(client: TestClient, db_session: Session):
    ws_a = Workspace(name="WS A Audit", slug="ws-a-aud")
    ws_b = Workspace(name="WS B Audit", slug="ws-b-aud")
    db_session.add_all([ws_a, ws_b])
    db_session.commit()

    user_a = User(
        workspace_id=ws_a.id,
        email="eng_a_aud@test.com",
        hashed_password=hash_password("password"),
        role="engineer",
    )
    log_b = AuditLog(
        workspace_id=ws_b.id,
        action="delete_database",
        resource_type="service",
        resource_id="svc_secret_99",
    )
    db_session.add_all([user_a, log_b])
    db_session.commit()

    token_a = create_access_token(subject=user_a.id, workspace_id=ws_a.id, role="engineer")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    resp = client.get("/api/v1/audit-logs/", headers=headers_a)
    assert resp.status_code == 200
    data = resp.json()
    # Workspace A's user must not see Workspace B's audit logs
    log_ids = [entry["id"] for entry in data]
    assert log_b.id not in log_ids
