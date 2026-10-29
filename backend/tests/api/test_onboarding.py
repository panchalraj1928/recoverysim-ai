"""
Tests for explicit Supabase user onboarding workflow.
Verifies token verification, email confirmation check, atomic workspace & user creation,
idempotency, identity collision rejection, and role escalation prevention.
"""

from datetime import UTC, datetime, timedelta

import jwt
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import EXTERNAL_AUTH_DISABLED_PASSWORD, verify_password
from app.models.user import User
from app.models.workspace import Workspace
from tests.security.test_supabase_auth_integration import (
    TEST_SUPABASE_JWT_SECRET,
    TEST_SUPABASE_URL,
    generate_mock_supabase_token,
    generate_realistic_supabase_token,
)


def test_onboarding_unauthenticated_request_rejected(client: TestClient):
    """Unauthenticated requests without a Bearer token must fail with 401."""
    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Acme Corp"},
    )
    assert resp.status_code == 401


def test_onboarding_unverified_email_token_rejected(client: TestClient, monkeypatch):
    """Tokens where email_verified is False must fail with 401."""
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)

    unverified_token = generate_mock_supabase_token(
        user_id="unverified-user-123",
        email="unverified@acme.com",
        email_verified=False,
    )
    headers = {"Authorization": f"Bearer {unverified_token}"}

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Acme Corp"},
        headers=headers,
    )
    assert resp.status_code == 401
    assert "confirmed" in resp.json()["error"]["message"].lower()


def test_onboarding_atomic_success(client: TestClient, db_session: Session, monkeypatch):
    """
    Verified token successfully provisions initial workspace and user record atomically.
    User is granted admin role on their new workspace.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)

    supa_uuid = "new-corp-admin-uuid-0001"
    token = generate_mock_supabase_token(
        user_id=supa_uuid,
        email="founder@newcorp.com",
        email_verified=True,
    )
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "New Corp Global", "full_name": "Alice Founder"},
        headers=headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["already_onboarded"] is False
    assert data["workspace_name"] == "New Corp Global"
    assert data["role"] == "admin"
    assert data["email"] == "founder@newcorp.com"

    # Verify user can immediately access protected endpoints with their Supabase token
    me_resp = client.get("/api/v1/users/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["workspace_id"] == data["workspace_id"]


def test_onboarding_idempotent_duplicate_request(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    Repeated calls to onboarding by the same Supabase identity do NOT create duplicate workspaces
    and return the existing workspace with already_onboarded=True.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)

    supa_uuid = "repeat-caller-uuid-0002"
    token = generate_mock_supabase_token(
        user_id=supa_uuid,
        email="repeat@company.com",
        email_verified=True,
    )
    headers = {"Authorization": f"Bearer {token}"}

    # First call
    resp1 = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "First Attempt Workspace"},
        headers=headers,
    )
    assert resp1.status_code == 201
    ws1_id = resp1.json()["workspace_id"]

    # Second call with different workspace name attempt
    resp2 = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Malicious Second Workspace"},
        headers=headers,
    )
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert data2["already_onboarded"] is True
    assert data2["workspace_id"] == ws1_id  # Kept in existing workspace!
    assert data2["workspace_name"] == "First Attempt Workspace"


def test_onboarding_user_metadata_email_verified_rejected(client: TestClient, monkeypatch):
    """
    SECURITY TEST: An attacker supplying email_verified=True strictly inside user_metadata
    (client-writable) while unverified at server level MUST be rejected with 401.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)

    now = datetime.now(UTC)
    payload = {
        "iss": f"{TEST_SUPABASE_URL}/auth/v1",
        "sub": "attacker-metadata-exploit-uuid",
        "aud": "authenticated",
        "role": "authenticated",
        "email": "attacker@exploit.com",
        "email_verified": False,
        "app_metadata": {"provider": "email", "email_verified": False},
        "user_metadata": {"email_verified": True},  # Attacker attempt!
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=3600)).timestamp()),
    }
    forged_token = jwt.encode(
        payload, TEST_SUPABASE_JWT_SECRET, algorithm="HS256", headers={"typ": "JWT", "alg": "HS256"}
    )
    headers = {"Authorization": f"Bearer {forged_token}"}

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Exploit WS"},
        headers=headers,
    )
    assert resp.status_code == 401
    assert "confirmed" in resp.json()["error"]["message"].lower()


def test_onboarding_email_confirmed_at_timestamp_accepted(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    Legitimate GoTrue token containing 'email_confirmed_at' timestamp (standard Supabase claim)
    is accepted even if top-level boolean email_verified is not present.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)

    now = datetime.now(UTC)
    payload = {
        "iss": f"{TEST_SUPABASE_URL}/auth/v1",
        "sub": "timestamp-confirmed-uuid-101",
        "aud": "authenticated",
        "role": "authenticated",
        "email": "confirmed_at@example.com",
        "email_confirmed_at": "2026-10-27T10:00:00Z",
        "app_metadata": {"provider": "email"},
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=3600)).timestamp()),
    }
    valid_token = jwt.encode(
        payload, TEST_SUPABASE_JWT_SECRET, algorithm="HS256", headers={"typ": "JWT", "alg": "HS256"}
    )
    headers = {"Authorization": f"Bearer {valid_token}"}

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Confirmed At Corp"},
        headers=headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["already_onboarded"] is False
    assert data["workspace_name"] == "Confirmed At Corp"


def test_onboarding_safe_linking_policy_disabled_rejects(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    If an account with the matching email already exists without a Supabase identity,
    and ALLOW_AUTO_ACCOUNT_LINKING=False, onboarding rejects with 403 to prevent unapproved account linkage.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "ALLOW_AUTO_ACCOUNT_LINKING", False)

    ws = Workspace(name="Unlinked WS", slug="unlinked-ws")
    db_session.add(ws)
    db_session.commit()

    legacy_user = User(
        workspace_id=ws.id,
        email="legacy_unlinked@company.com",
        supabase_auth_user_id=None,
        auth_provider="local",
    )
    db_session.add(legacy_user)
    db_session.commit()

    token = generate_mock_supabase_token(
        user_id="new-linking-attempt-uuid",
        email="legacy_unlinked@company.com",
        email_verified=True,
    )
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Linking Attempt"},
        headers=headers,
    )
    assert resp.status_code == 403
    assert "conflict" in resp.json()["error"]["message"].lower()


def test_onboarding_legacy_email_with_linking_enabled_directs_to_login(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    Even with ALLOW_AUTO_ACCOUNT_LINKING=True, calling onboarding with an existing legacy email
    is REJECTED with 403, preventing duplicate workspace creation and directing user to login.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "ALLOW_AUTO_ACCOUNT_LINKING", True)

    ws = Workspace(name="Existing Org", slug="existing-org")
    db_session.add(ws)
    db_session.commit()

    legacy_user = User(
        workspace_id=ws.id,
        email="legacy_member@company.com",
        supabase_auth_user_id=None,
        auth_provider="local",
    )
    db_session.add(legacy_user)
    db_session.commit()

    token = generate_mock_supabase_token(
        user_id="linking-candidate-uuid-99",
        email="legacy_member@company.com",
        email_verified=True,
    )
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Should Be Rejected"},
        headers=headers,
    )
    assert resp.status_code == 403
    assert "already exists" in resp.json()["error"]["message"].lower()
    assert "log in directly" in resp.json()["error"]["message"].lower()


def test_onboarding_legacy_email_unverified_email_insufficient_auth(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    If the token has an unverified email, the onboarding request fails immediately with 401
    regardless of whether a legacy account exists.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "ALLOW_AUTO_ACCOUNT_LINKING", True)

    unverified_token = generate_mock_supabase_token(
        user_id="unverified-candidate-uuid",
        email="unverified_legacy@company.com",
        email_verified=False,
    )
    headers = {"Authorization": f"Bearer {unverified_token}"}

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Unverified Attempt"},
        headers=headers,
    )
    assert resp.status_code == 401
    assert "confirmed" in resp.json()["error"]["message"].lower()


def test_account_linking_in_login_flow(client: TestClient, db_session: Session, monkeypatch):
    """
    Verifies that safe account linking occurs through the authenticated user endpoint (/users/me)
    when ALLOW_AUTO_ACCOUNT_LINKING=True and the token email is verified.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "ALLOW_AUTO_ACCOUNT_LINKING", True)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    ws = Workspace(name="Migration Org", slug="migration-org")
    db_session.add(ws)
    db_session.commit()

    legacy_user = User(
        workspace_id=ws.id,
        email="migrating_user@company.com",
        supabase_auth_user_id=None,
        auth_provider="local",
        role="engineer",
    )
    db_session.add(legacy_user)
    db_session.commit()

    token = generate_mock_supabase_token(
        user_id="newly-bound-supabase-uuid-555",
        email="migrating_user@company.com",
        email_verified=True,
    )
    headers = {"Authorization": f"Bearer {token}"}

    # Calling /users/me links the account
    me_resp = client.get("/api/v1/users/me", headers=headers)
    assert me_resp.status_code == 200
    data = me_resp.json()
    assert data["email"] == "migrating_user@company.com"
    assert data["workspace_id"] == ws.id

    # Verify DB was updated
    db_session.refresh(legacy_user)
    assert legacy_user.supabase_auth_user_id == "newly-bound-supabase-uuid-555"
    assert legacy_user.auth_provider == "supabase"


def test_onboarding_identity_collision_rejection(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    If a user with this email already exists and is already linked to a different Supabase UUID,
    the onboarding attempt is rejected with 403 to prevent identity hijacking.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)

    ws = Workspace(name="Victim WS", slug="victim-ws")
    db_session.add(ws)
    db_session.commit()

    victim_user = User(
        workspace_id=ws.id,
        email="victim@company.com",
        supabase_auth_user_id="legitimate-owner-uuid-8888",
        auth_provider="supabase",
    )
    db_session.add(victim_user)
    db_session.commit()

    # Attacker with a new Supabase UUID attempts to onboard with victim's email
    attacker_token = generate_mock_supabase_token(
        user_id="attacker-uuid-9999",
        email="victim@company.com",
        email_verified=True,
    )
    headers = {"Authorization": f"Bearer {attacker_token}"}

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Attacker Hijack"},
        headers=headers,
    )
    assert resp.status_code == 403
    assert "conflict" in resp.json()["error"]["message"].lower()


def test_onboarding_does_not_permit_role_escalation_for_existing_member(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    An existing ordinary member (e.g. viewer or engineer) cannot elevate themselves to admin
    by calling the onboarding endpoint.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)

    ws = Workspace(name="Engineering Team", slug="eng-team")
    db_session.add(ws)
    db_session.commit()

    engineer_user = User(
        workspace_id=ws.id,
        email="engineer@engteam.com",
        role="engineer",
        supabase_auth_user_id="engineer-uuid-7777",
        auth_provider="supabase",
    )
    db_session.add(engineer_user)
    db_session.commit()

    token = generate_mock_supabase_token(
        user_id="engineer-uuid-7777",
        email="engineer@engteam.com",
        email_verified=True,
    )
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Try Escalate To Admin"},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["already_onboarded"] is True
    assert data["role"] == "engineer"  # Role was NOT escalated to admin!
    assert data["workspace_id"] == ws.id


def test_onboarding_realistic_token_lifecycle_success(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    Full onboarding lifecycle test with realistic Supabase token (no fabricated claims):
    1. Pre-onboarding: GET /api/v1/users/me returns 401 ("User associated with this token does not exist.")
    2. Onboarding: GoTrue mock confirms email -> POST /api/v1/onboarding/workspace succeeds (201 Created)
    3. Post-onboarding: Subsequent GET /api/v1/users/me immediately succeeds with HTTP 200 and workspace_id
    """
    import httpx

    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "test-anon-key")

    realistic_uid = "realistic-founder-uuid-9999"
    email = "founder@realistic-test.com"
    token = generate_realistic_supabase_token(user_id=realistic_uid, email=email)
    headers = {"Authorization": f"Bearer {token}"}

    # Step 1: Pre-onboarding check -> User row does not exist in DB yet
    pre_resp = client.get("/api/v1/users/me", headers=headers)
    assert pre_resp.status_code == 401
    assert "User associated with this token does not exist" in pre_resp.json()["error"]["message"]

    # Step 2: Authoritative GoTrue verification via mocked transport
    def mock_gotrue_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {token}"
        assert request.headers["apikey"] == "test-anon-key"
        return httpx.Response(
            200,
            json={
                "id": realistic_uid,
                "email": email,
                "email_confirmed_at": "2026-10-29T12:00:00Z",
                "confirmed_at": "2026-10-29T12:00:00Z",
            },
        )

    # Monkeypatch httpx.Client in app.core.security so onboarding uses our mock
    real_client_cls = httpx.Client

    def mock_client_factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(mock_gotrue_handler)
        return real_client_cls(*args, **kwargs)

    monkeypatch.setattr("app.core.security.httpx.Client", mock_client_factory)

    onboard_resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Realistic Dynamics", "full_name": "Robin Founder"},
        headers=headers,
    )
    assert onboard_resp.status_code == 201
    data = onboard_resp.json()
    assert data["already_onboarded"] is False
    assert data["workspace_name"] == "Realistic Dynamics"
    assert data["role"] == "admin"
    assert data["email"] == email

    # Step 3: Immediate post-onboarding profile retrieval
    post_resp = client.get("/api/v1/users/me", headers=headers)
    assert post_resp.status_code == 200
    profile = post_resp.json()
    assert profile["workspace_id"] == data["workspace_id"]
    assert profile["email"] == email
    assert profile["role"] == "admin"


def test_onboarding_realistic_token_unconfirmed_email_rejected(client: TestClient, monkeypatch):
    """
    Realistic Supabase token where GoTrue reports email_confirmed_at=None
    must be strictly rejected with HTTP 401.
    """
    import httpx

    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "test-anon-key")

    uid = "unconfirmed-user-uuid-1111"
    email = "unconfirmed@company.com"
    token = generate_realistic_supabase_token(user_id=uid, email=email)
    headers = {"Authorization": f"Bearer {token}"}

    def mock_unconfirmed_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": uid,
                "email": email,
                "email_confirmed_at": None,
                "confirmed_at": None,
            },
        )

    real_client_cls = httpx.Client
    monkeypatch.setattr(
        "app.core.security.httpx.Client",
        lambda *args, **kwargs: real_client_cls(
            *args, **{**kwargs, "transport": httpx.MockTransport(mock_unconfirmed_handler)}
        ),
    )

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Should Fail"},
        headers=headers,
    )
    assert resp.status_code == 401
    assert "confirmed" in resp.json()["error"]["message"].lower()


def test_onboarding_realistic_token_gotrue_timeout_fails_closed(client: TestClient, monkeypatch):
    """
    When GoTrue times out during email confirmation verification,
    the endpoint must fail closed and reject with HTTP 401.
    """
    import httpx

    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "test-anon-key")

    uid = "timeout-user-uuid-2222"
    token = generate_realistic_supabase_token(user_id=uid, email="timeout@company.com")
    headers = {"Authorization": f"Bearer {token}"}

    def mock_timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("GoTrue request timeout")

    real_client_cls = httpx.Client
    monkeypatch.setattr(
        "app.core.security.httpx.Client",
        lambda *args, **kwargs: real_client_cls(
            *args, **{**kwargs, "transport": httpx.MockTransport(mock_timeout_handler)}
        ),
    )

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Timeout Workspace"},
        headers=headers,
    )
    assert resp.status_code == 401
    assert "confirmed" in resp.json()["error"]["message"].lower()


def test_onboarding_realistic_token_subject_mismatch_rejected(client: TestClient, monkeypatch):
    """
    When GoTrue returns a user ID that does not match the token's 'sub',
    the request must be rejected with HTTP 401.
    """
    import httpx

    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "test-anon-key")

    uid = "real-user-uuid-3333"
    token = generate_realistic_supabase_token(user_id=uid, email="mismatch@company.com")
    headers = {"Authorization": f"Bearer {token}"}

    def mock_mismatch_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "different-user-uuid-9999",
                "email": "mismatch@company.com",
                "email_confirmed_at": "2026-10-29T10:00:00Z",
            },
        )

    real_client_cls = httpx.Client
    monkeypatch.setattr(
        "app.core.security.httpx.Client",
        lambda *args, **kwargs: real_client_cls(
            *args, **{**kwargs, "transport": httpx.MockTransport(mock_mismatch_handler)}
        ),
    )

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Mismatch Workspace"},
        headers=headers,
    )
    assert resp.status_code == 401


def test_onboarding_legacy_local_token_rejected(client: TestClient, monkeypatch):
    """
    If a caller accidentally transmits a legacy local JWT to the Supabase onboarding endpoint,
    it must be strictly rejected with HTTP 401.
    """
    from app.core.security import create_access_token

    local_token = create_access_token(
        subject="local-user-123",
        workspace_id="ws-local-456",
        role="admin",
    )
    headers = {"Authorization": f"Bearer {local_token}"}

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Accidental Local"},
        headers=headers,
    )
    assert resp.status_code == 401


def test_onboarding_persists_disabled_password_hash_and_prevents_local_login(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    Onboarding must persist an unusable password hash (EXTERNAL_AUTH_DISABLED_PASSWORD)
    and auth_provider='supabase', preventing local password login attempts from succeeding.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)

    supa_uuid = "disabled-pwd-test-uuid-42"
    user_email = "disabled_pwd@acme.org"
    token = generate_mock_supabase_token(
        user_id=supa_uuid,
        email=user_email,
        email_verified=True,
    )
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/onboarding/workspace",
        json={"workspace_name": "Secure External Corp"},
        headers=headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    user_id = data["user_id"]

    # Verify database state
    user = db_session.query(User).filter(User.id == user_id).first()
    assert user is not None
    assert user.auth_provider == "supabase"
    assert user.hashed_password == EXTERNAL_AUTH_DISABLED_PASSWORD
    assert verify_password("AnyPassword123!", user.hashed_password) is False

    # Verify local password login endpoint strictly rejects this account
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": user_email, "password": "AnyPassword123!"},
    )
    assert login_resp.status_code == 401
    assert "supabase" in login_resp.json()["error"]["message"].lower()


def test_onboarding_sqlite_not_null_hashed_password_compatibility(tmp_path):
    """
    Simulates SQLite tables where hashed_password VARCHAR(255) NOT NULL is strictly enforced.
    Ensures OnboardingService persists valid non-null unmatchable password without raising IntegrityError.
    """
    import sqlite3

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.schemas.onboarding import OnboardingWorkspaceRequest
    from app.services.onboarding_service import OnboardingService

    db_file = str(tmp_path / "test_not_null.db")
    conn = sqlite3.connect(db_file)
    conn.execute(
        """
        CREATE TABLE workspaces (
            id VARCHAR(64) PRIMARY KEY,
            name VARCHAR(128) NOT NULL,
            slug VARCHAR(128) UNIQUE NOT NULL,
            description TEXT,
            is_active BOOLEAN NOT NULL DEFAULT 1,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE users (
            id VARCHAR(64) PRIMARY KEY,
            workspace_id VARCHAR(64) NOT NULL REFERENCES workspaces(id),
            email VARCHAR(255) UNIQUE NOT NULL,
            hashed_password VARCHAR(255) NOT NULL,
            full_name VARCHAR(255),
            role VARCHAR(32) NOT NULL,
            is_active BOOLEAN NOT NULL,
            is_superuser BOOLEAN NOT NULL,
            supabase_auth_user_id VARCHAR(64) UNIQUE,
            auth_provider VARCHAR(32) NOT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()

    engine = create_engine(f"sqlite:///{db_file}")
    TestSession = sessionmaker(bind=engine)
    session = TestSession()

    try:
        service = OnboardingService(session)
        claims = {"sub": "sqlite-notnull-uuid-1", "email": "sqlite_notnull@test.com"}
        req = OnboardingWorkspaceRequest(workspace_name="Strict SQLite Corp")
        result = service.onboard_initial_workspace(claims, req)

        assert result.workspace_name == "Strict SQLite Corp"
        assert result.already_onboarded is False
        assert result.role == "admin"

        created_user = session.query(User).filter(User.id == result.user_id).first()
        assert created_user is not None
        assert created_user.hashed_password == EXTERNAL_AUTH_DISABLED_PASSWORD
    finally:
        session.close()
        engine.dispose()
