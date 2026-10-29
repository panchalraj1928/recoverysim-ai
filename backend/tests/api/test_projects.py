from fastapi.testclient import TestClient


def test_project_crud_lifecycle(client: TestClient, auth_headers: dict):
    # 1. Create project
    create_payload = {
        "name": "Reliability Testing Platform",
        "slug": "reliability-platform",
        "description": "Project for automated DR tests",
        "environment": "staging",
    }
    create_resp = client.post("/api/v1/projects/", json=create_payload, headers=auth_headers)
    assert create_resp.status_code == 201
    prj = create_resp.json()
    assert prj["name"] == "Reliability Testing Platform"
    project_id = prj["id"]

    # 2. Get project
    get_resp = client.get(f"/api/v1/projects/{project_id}", headers=auth_headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == project_id

    # 3. List projects
    list_resp = client.get("/api/v1/projects/", headers=auth_headers)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) >= 1
