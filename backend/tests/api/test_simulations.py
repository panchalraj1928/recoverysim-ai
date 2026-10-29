from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.factories import TestFactory


def test_simulation_api_lifecycle(
    client: TestClient, auth_headers: dict, db_session: Session, test_workspace
):
    # 1. Create project
    prj = TestFactory.create_project(db_session, test_workspace.id, environment="staging")

    # 2. List scenarios
    scenarios_resp = client.get("/api/v1/simulations/scenarios", headers=auth_headers)
    assert scenarios_resp.status_code == 200
    assert len(scenarios_resp.json()) == 5

    # 3. Trigger simulation
    trigger_payload = {
        "project_id": prj.id,
        "scenario_type": "service_unavailable",
        "parameters": {"target_service": "auth-api"},
    }
    trigger_resp = client.post(
        "/api/v1/simulations/trigger",
        json=trigger_payload,
        headers=auth_headers,
    )
    assert trigger_resp.status_code == 201
    sim_data = trigger_resp.json()
    assert sim_data["status"] == "completed"
    assert "report" in sim_data["results"]
