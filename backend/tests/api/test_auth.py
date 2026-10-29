from fastapi.testclient import TestClient


def test_auth_registration_and_login(client: TestClient):
    # 1. Register
    reg_payload = {
        "email": "new_engineer@example.com",
        "password": "StrongPassword123!",
        "full_name": "New Engineer",
    }
    reg_resp = client.post("/api/v1/auth/register", json=reg_payload)
    assert reg_resp.status_code == 201
    reg_data = reg_resp.json()
    assert "access_token" in reg_data
    assert reg_data["role"] == "engineer"

    # 2. Login
    login_payload = {
        "email": "new_engineer@example.com",
        "password": "StrongPassword123!",
    }
    login_resp = client.post("/api/v1/auth/login", json=login_payload)
    assert login_resp.status_code == 200
    login_data = login_resp.json()
    assert "access_token" in login_data


def test_auth_invalid_credentials(client: TestClient):
    payload = {
        "email": "nonexistent@example.com",
        "password": "WrongPassword123!",
    }
    resp = client.post("/api/v1/auth/login", json=payload)
    assert resp.status_code == 401


def test_dedicated_workspace_creator_assigned_admin_and_audited(client: TestClient):
    """
    Verifies that when a user registers with a dedicated workspace_name:
    1. They are assigned the 'admin' role for their new workspace.
    2. Duplicate registration of the same email is rejected with structured 422 VALIDATION_FAILED.
    3. An audit log record ('user.registered') is persisted for the workspace.
    """
    reg_payload = {
        "email": "workspace_founder@resilience.io",
        "password": "StrongPassword123!",
        "full_name": "Workspace Founder",
        "workspace_name": "Founder Dedicated Org",
    }
    reg_resp = client.post("/api/v1/auth/register", json=reg_payload)
    assert reg_resp.status_code == 201
    reg_data = reg_resp.json()
    assert reg_data["role"] == "admin"

    # Duplicate email registration must return structured 422 error envelope
    dup_resp = client.post("/api/v1/auth/register", json=reg_payload)
    assert dup_resp.status_code == 422
    dup_body = dup_resp.json()
    assert dup_body["error"]["code"] == "VALIDATION_FAILED"
    assert "already registered" in dup_body["error"]["message"]

    # Verify audit log persistence
    headers = {"Authorization": f"Bearer {reg_data['access_token']}"}
    audit_resp = client.get("/api/v1/audit-logs/", headers=headers)
    assert audit_resp.status_code == 200
    logs = audit_resp.json()
    assert any(log["action"] == "user.registered" for log in logs)
