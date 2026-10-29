import io

from fastapi.testclient import TestClient


def test_full_platform_end_to_end_workflow(client: TestClient):
    # Step 1: Register engineer
    reg_resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "e2e_lead@example.com",
            "password": "Password123!",
            "full_name": "E2E Lead",
            "workspace_name": "E2E Disaster Recovery Corp",
        },
    )
    assert reg_resp.status_code == 201
    auth_data = reg_resp.json()
    token = auth_data["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Step 2: Create Project
    prj_resp = client.post(
        "/api/v1/projects/",
        json={
            "name": "Payments Infrastructure",
            "slug": "payments-infra",
            "environment": "staging",
        },
        headers=headers,
    )
    assert prj_resp.status_code == 201
    project_id = prj_resp.json()["id"]

    # Step 3: Register Monitored Service
    svc_resp = client.post(
        "/api/v1/services/",
        json={
            "project_id": project_id,
            "name": "Checkout Gateway",
            "service_type": "api",
            "criticality": "tier_1",
            "health_endpoint": "/healthz",
        },
        headers=headers,
    )
    assert svc_resp.status_code == 201

    # Step 4: Upload Runbook Document
    runbook_text = (
        "# Checkout Gateway Emergency DR\n\n"
        "In the event of 503 errors:\n"
        "1. Failover database read-replica.\n"
        "2. Restart payment worker pools.\n"
        "3. Confirm healthz returns 200."
    )
    doc_resp = client.post(
        "/api/v1/documents/upload",
        files={
            "file": ("dr_checkout.md", io.BytesIO(runbook_text.encode("utf-8")), "text/markdown")
        },
        data={"title": "Checkout DR Guide"},
        headers=headers,
    )
    assert doc_resp.status_code == 201
    assert "id" in doc_resp.json()

    # Step 5: Query Knowledge Base
    rag_resp = client.post(
        "/api/v1/knowledge/query",
        json={"query": "How to resolve checkout gateway 503 errors?"},
        headers=headers,
    )
    assert rag_resp.status_code == 200
    assert rag_resp.json()["grounded"] is True

    # Step 6: Trigger Controlled Failure Simulation
    sim_resp = client.post(
        "/api/v1/simulations/trigger",
        json={
            "project_id": project_id,
            "scenario_type": "service_unavailable",
            "parameters": {"target_service": "Checkout Gateway"},
        },
        headers=headers,
    )
    assert sim_resp.status_code == 201
    assert sim_resp.json()["status"] == "completed"

    # Step 7: Create Incident & Review Recovery Plan
    inc_resp = client.post(
        "/api/v1/incidents/",
        json={
            "project_id": project_id,
            "title": "Checkout Gateway Degradation",
            "severity": "critical",
            "impact_summary": "503 errors observed on checkout gateway API",
        },
        headers=headers,
    )
    assert inc_resp.status_code == 201
    inc_id = inc_resp.json()["id"]
    assert inc_resp.json()["approval_status"] == "pending_approval"

    # Step 8: Human-in-the-Loop Approval Gate
    approve_resp = client.post(
        f"/api/v1/recovery/{inc_id}/approve",
        json={"incident_id": inc_id, "approve": True, "reasoning": "Authorized DR drill execution"},
        headers=headers,
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["approval_status"] == "approved"

    # Step 9: Authorized Execution (Dry-Run Mode) & Verification
    exec_resp = client.post(
        f"/api/v1/recovery/{inc_id}/execute?dry_run=true",
        headers=headers,
    )
    assert exec_resp.status_code == 200
    exec_data = exec_resp.json()
    assert exec_data["status"] == "completed"
    assert exec_data["verified_restored"] is True

    # Step 10: Check Evaluations Recorded
    eval_resp = client.get("/api/v1/evaluations/", headers=headers)
    assert eval_resp.status_code == 200
    assert len(eval_resp.json()) >= 1
