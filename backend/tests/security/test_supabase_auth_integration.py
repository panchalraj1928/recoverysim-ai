"""
Security & Integration tests for Supabase Auth migration, cryptographic JWT claim verification,
secure account linking, and cross-workspace read/write isolation.

[Test Classification Notice]:
- Tests in this file test FastAPI application-layer enforcement, JWT cryptographic verification,
  and transaction context propagation using the local SQLite test database.
- Database-level PostgreSQL Row Level Security (RLS) enforcement can only be proven in a live
  PostgreSQL test environment (clearly documented in the audit report).
"""

from datetime import UTC, datetime, timedelta

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models.project import Project
from app.models.service import Service
from app.models.user import User
from app.models.workspace import Workspace

TEST_SUPABASE_JWT_SECRET = "test-supabase-jwt-secret-for-signing-tokens-32bytes!"
TEST_SUPABASE_URL = "https://test-project.supabase.co"


def generate_mock_supabase_token(
    user_id: str,
    email: str,
    secret: str = TEST_SUPABASE_JWT_SECRET,
    expires_in_seconds: int = 3600,
    issuer: str = f"{TEST_SUPABASE_URL}/auth/v1",
    audience: str = "authenticated",
    algorithm: str = "HS256",
    token_type: str = "JWT",
    email_verified: bool = True,
    private_key: str | None = None,
    extra_headers: dict | None = None,
) -> str:
    """Generates a signed JWT matching the exact payload format produced by Supabase GoTrue Auth."""
    now = datetime.now(UTC)
    payload = {
        "iss": issuer,
        "sub": user_id,
        "aud": audience,
        "role": "authenticated",
        "email": email,
        "email_verified": email_verified,
        "app_metadata": {
            "provider": "email",
            "providers": ["email"],
            "email_verified": email_verified,
        },
        "user_metadata": {"name": "Test User", "email_verified": email_verified},
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_in_seconds)).timestamp()),
    }
    headers = {"typ": token_type, "alg": algorithm}
    if extra_headers:
        headers.update(extra_headers)

    if private_key:
        return jwt.encode(payload, private_key, algorithm=algorithm, headers=headers)
    return jwt.encode(payload, secret, algorithm=algorithm, headers=headers)


def generate_realistic_supabase_token(
    user_id: str,
    email: str,
    secret: str = TEST_SUPABASE_JWT_SECRET,
    expires_in_seconds: int = 3600,
    issuer: str = f"{TEST_SUPABASE_URL}/auth/v1",
    audience: str = "authenticated",
    algorithm: str = "HS256",
    token_type: str = "JWT",
    private_key: str | None = None,
    extra_headers: dict | None = None,
) -> str:
    """
    Generates a realistic signed JWT matching authentic Supabase GoTrue Auth tokens.
    CRITICAL: Does NOT include fabricated email_verified or email_confirmed_at claims.
    """
    now = datetime.now(UTC)
    payload = {
        "iss": issuer,
        "sub": user_id,
        "aud": audience,
        "role": "authenticated",
        "email": email,
        "app_metadata": {
            "provider": "email",
            "providers": ["email"],
        },
        "user_metadata": {"full_name": "Authentic User"},
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_in_seconds)).timestamp()),
    }
    headers = {"typ": token_type, "alg": algorithm}
    if extra_headers:
        headers.update(extra_headers)

    if private_key:
        return jwt.encode(payload, private_key, algorithm=algorithm, headers=headers)
    return jwt.encode(payload, secret, algorithm=algorithm, headers=headers)


# ==============================================================================
# 1. JWT Verification & Negative Tests
# ==============================================================================


def test_supabase_jwt_verification_and_workspace_derivation(
    client: TestClient, db_session: Session, monkeypatch
):
    """Verifies that a valid Supabase Auth JWT is accepted and workspace is derived from trusted DB record."""
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    ws = Workspace(name="Supabase Workspace", slug="sb-ws")
    db_session.add(ws)
    db_session.commit()

    user_uuid = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
    user = User(
        id=user_uuid,
        workspace_id=ws.id,
        email="supabase_user@test.com",
        auth_provider="supabase",
        role="engineer",
    )
    db_session.add(user)
    db_session.commit()

    token = generate_mock_supabase_token(user_id=user_uuid, email="supabase_user@test.com")
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == user_uuid
    assert data["email"] == "supabase_user@test.com"
    assert data["workspace_id"] == ws.id


def test_supabase_jwt_explicit_supabase_auth_user_id_mapping(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    Verifies that when an internal user has an explicit supabase_auth_user_id mapping,
    the incoming Supabase sub UUID resolves to the internal user record without ambiguity.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    ws = Workspace(name="Mapped WS", slug="mapped-ws")
    db_session.add(ws)
    db_session.commit()

    internal_user = User(
        id="usr_internal_789",
        workspace_id=ws.id,
        email="mapped_engineer@test.com",
        supabase_auth_user_id="supa-uuid-9999-aaaa",
        auth_provider="supabase",
        role="engineer",
    )
    db_session.add(internal_user)
    db_session.commit()

    token = generate_mock_supabase_token(
        user_id="supa-uuid-9999-aaaa", email="mapped_engineer@test.com"
    )
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == "usr_internal_789"
    assert resp.json()["workspace_id"] == ws.id


def test_supabase_jwt_negative_wrong_issuer(client: TestClient, db_session: Session, monkeypatch):
    """Negative test: Token from unexpected or malicious issuer is rejected with 401."""
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    token = generate_mock_supabase_token(
        user_id="some-id",
        email="user@test.com",
        issuer="https://attacker-project.supabase.co/auth/v1",
    )
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 401


def test_supabase_jwt_negative_wrong_audience(client: TestClient, db_session: Session, monkeypatch):
    """Negative test: Token with invalid audience is rejected with 401."""
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    token = generate_mock_supabase_token(
        user_id="some-id", email="user@test.com", audience="wrong_aud"
    )
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 401


def test_supabase_jwt_negative_disallowed_algorithm(
    client: TestClient, db_session: Session, monkeypatch
):
    """Negative test: Token with 'none' or disallowed algorithm is rejected with 401."""
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    # Construct unsecured token
    unsecured_token = jwt.encode(
        {
            "iss": f"{TEST_SUPABASE_URL}/auth/v1",
            "sub": "attacker",
            "aud": "authenticated",
            "exp": 9999999999,
        },
        key="",
        algorithm="none",
    )
    headers = {"Authorization": f"Bearer {unsecured_token}"}

    resp = client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 401


def test_supabase_jwt_negative_tampered_signature(
    client: TestClient, db_session: Session, monkeypatch
):
    """Negative test: Token signed with wrong secret key is rejected with 401."""
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    tampered_token = generate_mock_supabase_token(
        user_id="fake-uuid", email="hacker@test.com", secret="wrong-secret-key-32bytes-padding!!"
    )
    headers = {"Authorization": f"Bearer {tampered_token}"}

    resp = client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 401


def test_supabase_jwt_negative_expired_token(client: TestClient, db_session: Session, monkeypatch):
    """Negative test: Expired Supabase token is rejected with 401."""
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    expired_token = generate_mock_supabase_token(
        user_id="user-uuid-123", email="user@test.com", expires_in_seconds=-300
    )
    headers = {"Authorization": f"Bearer {expired_token}"}

    resp = client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 401


def test_supabase_jwt_negative_invalid_token_type(
    client: TestClient, db_session: Session, monkeypatch
):
    """Negative test: Non-JWT token type (e.g. refresh token) is rejected with 401."""
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    bad_type_token = generate_mock_supabase_token(
        user_id="user-uuid-123", email="user@test.com", token_type="refresh"
    )
    headers = {"Authorization": f"Bearer {bad_type_token}"}

    resp = client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 401


def test_supabase_jwt_never_falls_back_to_legacy_secret(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    CRITICAL SECURITY TEST:
    Verifies that an invalid Supabase token is NEVER silently accepted by falling back
    to legacy verification, even if the legacy JWT_SECRET_KEY happens to be active.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    # Attacker crafts a token with Supabase issuer/audience, signed with backend's local JWT_SECRET_KEY
    # instead of the authoritative SUPABASE_JWT_SECRET.
    spoofed_token = generate_mock_supabase_token(
        user_id="victim_user",
        email="victim@test.com",
        secret=settings.JWT_SECRET_KEY,  # Signed with legacy secret, but pretending to be Supabase!
    )
    headers = {"Authorization": f"Bearer {spoofed_token}"}

    resp = client.get("/api/v1/users/me", headers=headers)
    # Must fail because it was identified as Supabase token and signature failed against SUPABASE_JWT_SECRET
    assert resp.status_code == 401


def test_asymmetric_rs256_token_verification(client: TestClient, db_session: Session, monkeypatch):
    """
    Verifies that asymmetric RS256 Supabase tokens (using RSA public key / JWKS)
    are verified properly and do not assume HS256.
    """
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "supabase")
    monkeypatch.setattr(settings, "SUPABASE_ALLOWED_ALGORITHMS", ["RS256", "HS256"])

    # Generate test RSA key pair
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    public_key = private_key.public_key()

    ws = Workspace(name="Asymmetric WS", slug="asym-ws")
    db_session.add(ws)
    db_session.commit()

    user = User(
        id="usr_asym_123",
        workspace_id=ws.id,
        email="asym@test.com",
        supabase_auth_user_id="asym-uuid-456",
        auth_provider="supabase",
    )
    db_session.add(user)
    db_session.commit()

    rs256_token = generate_mock_supabase_token(
        user_id="asym-uuid-456",
        email="asym@test.com",
        algorithm="RS256",
        private_key=private_pem,
        extra_headers={"kid": "test-rsa-key-1"},
    )

    # Monkeypatch decode_supabase_token to use public key for this test
    from app.core import security

    original_decode = security.decode_supabase_token
    monkeypatch.setattr(
        security,
        "decode_supabase_token",
        lambda token, **kwargs: original_decode(token, public_key=public_key, **kwargs),
    )

    headers = {"Authorization": f"Bearer {rs256_token}"}
    resp = client.get("/api/v1/users/me", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == "usr_asym_123"


# ==============================================================================
# 2. Secure Account Linking Edge Cases
# ==============================================================================


def test_account_linking_disabled_by_default_rejects_unmapped_email(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    Verifies that when ALLOW_AUTO_ACCOUNT_LINKING is False (the default),
    an unmapped Supabase user with a matching email is NOT automatically linked.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "ALLOW_AUTO_ACCOUNT_LINKING", False)

    ws = Workspace(name="Strict WS", slug="strict-ws")
    db_session.add(ws)
    db_session.commit()

    existing_user = User(
        id="usr_existing_1",
        workspace_id=ws.id,
        email="engineer@test.com",
        hashed_password=hash_password("pw"),
    )
    db_session.add(existing_user)
    db_session.commit()

    # Unmapped Supabase token with same email arrives
    token = generate_mock_supabase_token(user_id="supa_unmapped_uuid", email="engineer@test.com")
    resp = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 401
    error_msg = resp.json().get("error", {}).get("message") or resp.json().get("detail", "")
    assert "does not exist" in error_msg.lower()


def test_account_linking_rejects_unverified_email(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    Verifies that even if ALLOW_AUTO_ACCOUNT_LINKING is True, account linking is REJECTED
    if the Supabase token indicates the email is NOT verified.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "ALLOW_AUTO_ACCOUNT_LINKING", True)

    ws = Workspace(name="Unverified Link WS", slug="unver-ws")
    db_session.add(ws)
    db_session.commit()

    existing_user = User(
        id="usr_target_2",
        workspace_id=ws.id,
        email="unverified@test.com",
        hashed_password=hash_password("pw"),
    )
    db_session.add(existing_user)
    db_session.commit()

    # Token with email_verified = False
    token = generate_mock_supabase_token(
        user_id="attacker_uuid", email="unverified@test.com", email_verified=False
    )
    resp = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 401
    # Existing user's mapping was NOT modified
    db_session.refresh(existing_user)
    assert existing_user.supabase_auth_user_id is None


def test_account_linking_with_verified_email_succeeds_and_binds_permanently(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    Verifies that when ALLOW_AUTO_ACCOUNT_LINKING is explicitly enabled and email is verified,
    the account is safely and permanently bound to supabase_auth_user_id.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "ALLOW_AUTO_ACCOUNT_LINKING", True)

    ws = Workspace(name="Verified Link WS", slug="ver-ws")
    db_session.add(ws)
    db_session.commit()

    existing_user = User(
        id="usr_legacy_target",
        workspace_id=ws.id,
        email="verified_dev@test.com",
        hashed_password=hash_password("pw"),
    )
    db_session.add(existing_user)
    db_session.commit()

    token = generate_mock_supabase_token(
        user_id="supa_permanent_uuid", email="verified_dev@test.com", email_verified=True
    )
    resp = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    assert resp.json()["id"] == "usr_legacy_target"

    # Verify database was permanently updated
    db_session.refresh(existing_user)
    assert existing_user.supabase_auth_user_id == "supa_permanent_uuid"
    assert existing_user.auth_provider == "supabase"


def test_account_linking_rejects_conflict_if_already_bound(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    Verifies that if an account is already bound to identity A, a new identity B with the
    same email cannot hijack the account.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "ALLOW_AUTO_ACCOUNT_LINKING", True)

    ws = Workspace(name="Conflict WS", slug="conflict-ws")
    db_session.add(ws)
    db_session.commit()

    existing_user = User(
        id="usr_bound_already",
        workspace_id=ws.id,
        email="bound@test.com",
        supabase_auth_user_id="identity_A_uuid",
        auth_provider="supabase",
    )
    db_session.add(existing_user)
    db_session.commit()

    # Attacker with identity B
    token_b = generate_mock_supabase_token(
        user_id="identity_B_uuid", email="bound@test.com", email_verified=True
    )
    resp = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token_b}"})

    assert resp.status_code == 403
    error_msg = resp.json().get("error", {}).get("message") or resp.json().get("detail", "")
    assert "conflict" in error_msg.lower()


# ==============================================================================
# 3. Cross-Workspace Reads, Writes, Deletes & Reassignment Prevention
# ==============================================================================


def test_cross_workspace_read_write_isolation_with_supabase_auth(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    Verifies complete cross-workspace isolation for reads, updates, and deletes under Supabase Auth.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    # Tenant Alpha
    ws_a = Workspace(name="Tenant Alpha", slug="t-alpha")
    db_session.add(ws_a)
    db_session.commit()

    user_a = User(
        id="usr_alpha_1",
        workspace_id=ws_a.id,
        email="alice@alpha.corp",
        supabase_auth_user_id="supa_alpha_uuid",
        auth_provider="supabase",
        role="engineer",
    )
    prj_a = Project(
        workspace_id=ws_a.id, name="Alpha Core", slug="alpha-core", environment="production"
    )
    db_session.add_all([user_a, prj_a])
    db_session.commit()

    # Tenant Beta
    ws_b = Workspace(name="Tenant Beta", slug="t-beta")
    db_session.add(ws_b)
    db_session.commit()

    prj_b = Project(
        workspace_id=ws_b.id, name="Beta Confidential", slug="beta-conf", environment="production"
    )
    db_session.add(prj_b)
    db_session.commit()

    svc_b = Service(
        workspace_id=ws_b.id,
        project_id=prj_b.id,
        name="Beta Proprietary Engine",
        service_type="api",
    )
    db_session.add(svc_b)
    db_session.commit()

    token_a = generate_mock_supabase_token(user_id="supa_alpha_uuid", email="alice@alpha.corp")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # 1. READ ISOLATION
    assert client.get(f"/api/v1/projects/{prj_b.id}", headers=headers_a).status_code == 404
    assert client.get(f"/api/v1/services/{svc_b.id}", headers=headers_a).status_code == 404

    # 2. UPDATE ISOLATION
    assert (
        client.patch(
            f"/api/v1/projects/{prj_b.id}", json={"name": "Hacked"}, headers=headers_a
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/services/{svc_b.id}", json={"name": "Hacked"}, headers=headers_a
        ).status_code
        == 404
    )

    # 3. DELETE ISOLATION
    assert client.delete(f"/api/v1/projects/{prj_b.id}", headers=headers_a).status_code == 404
    assert client.delete(f"/api/v1/services/{svc_b.id}", headers=headers_a).status_code == 404


def test_cross_workspace_insert_forged_workspace_id_rejected(
    client: TestClient, db_session: Session, monkeypatch
):
    """
    Verifies that a client attempting to supply workspace_id in request body or headers
    cannot insert resources into another tenant's workspace.
    """
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    ws_a = Workspace(name="Tenant A WS", slug="tenant-a-ws")
    ws_b = Workspace(name="Tenant B WS", slug="tenant-b-ws")
    db_session.add_all([ws_a, ws_b])
    db_session.commit()

    user_a = User(
        id="usr_tenant_a",
        workspace_id=ws_a.id,
        email="a@tenant.com",
        supabase_auth_user_id="uuid_tenant_a",
        auth_provider="supabase",
        role="engineer",
    )
    db_session.add(user_a)
    db_session.commit()

    token_a = generate_mock_supabase_token(user_id="uuid_tenant_a", email="a@tenant.com")
    headers_a = {
        "Authorization": f"Bearer {token_a}",
        "X-Workspace-Id": ws_b.id,  # Spoofed header
    }

    # Attempt to create project in Workspace B
    resp = client.post(
        "/api/v1/projects/",
        json={"name": "Trojan Project", "slug": "trojan", "workspace_id": ws_b.id},
        headers=headers_a,
    )
    assert resp.status_code == 201
    created_prj = resp.json()
    # The created project MUST belong to user's authentic workspace A, NOT the injected workspace B!
    assert created_prj["workspace_id"] == ws_a.id
    assert created_prj["workspace_id"] != ws_b.id


def test_workspace_reassignment_forbidden(client: TestClient, db_session: Session, monkeypatch):
    """Verifies that an existing project cannot be reassigned to another workspace via PATCH."""
    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "AUTH_PROVIDER", "auto")

    ws_a = Workspace(name="Reassign WS A", slug="reassign-a")
    ws_b = Workspace(name="Reassign WS B", slug="reassign-b")
    db_session.add_all([ws_a, ws_b])
    db_session.commit()

    user_a = User(
        id="usr_reassign_a",
        workspace_id=ws_a.id,
        email="dev@reassign.com",
        supabase_auth_user_id="uuid_reassign_a",
        auth_provider="supabase",
        role="engineer",
    )
    prj_a = Project(workspace_id=ws_a.id, name="Original A", slug="orig-a")
    db_session.add_all([user_a, prj_a])
    db_session.commit()

    token_a = generate_mock_supabase_token(user_id="uuid_reassign_a", email="dev@reassign.com")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # Attempt to change workspace_id via PATCH
    resp = client.patch(
        f"/api/v1/projects/{prj_a.id}",
        json={"workspace_id": ws_b.id, "name": "Renamed A"},
        headers=headers_a,
    )
    assert resp.status_code == 200
    db_session.refresh(prj_a)
    assert prj_a.workspace_id == ws_a.id  # Remains in Workspace A


def test_missing_or_empty_identity_rejected(client: TestClient, db_session: Session, monkeypatch):
    """Verifies that requests missing Authorization header or carrying empty tokens are rejected with 401."""
    # 1. No Authorization header
    assert client.get("/api/v1/users/me").status_code == 401

    # 2. Empty Bearer token
    assert client.get("/api/v1/users/me", headers={"Authorization": "Bearer "}).status_code == 401

    # 3. Garbage token string
    assert (
        client.get("/api/v1/users/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code
        == 401
    )


def test_is_supabase_email_verified_rules():
    """
    Unit tests for the centralized is_supabase_email_verified helper.
    Ensures trusted server claims are accepted and client-writable user_metadata is rejected.
    """
    from app.core.security import is_supabase_email_verified

    # 1. Top-level email_verified is True
    assert is_supabase_email_verified({"email_verified": True}) is True

    # 2. Server app_metadata.email_verified is True
    assert is_supabase_email_verified({"app_metadata": {"email_verified": True}}) is True

    # 3. Server timestamp email_confirmed_at is present
    assert is_supabase_email_verified({"email_confirmed_at": "2026-10-27T10:00:00Z"}) is True

    # 4. Server timestamp confirmed_at is present
    assert is_supabase_email_verified({"confirmed_at": "2026-10-27T10:00:00Z"}) is True

    # 5. SECURITY CRITICAL: user_metadata is True, but server claims are absent/False -> MUST RETURN FALSE!
    assert (
        is_supabase_email_verified(
            {
                "email_verified": False,
                "app_metadata": {"email_verified": False},
                "user_metadata": {"email_verified": True},
            }
        )
        is False
    )

    # 6. Empty or invalid dictionary
    assert is_supabase_email_verified({}) is False
    assert is_supabase_email_verified(None) is False  # type: ignore[arg-type]


def test_is_supabase_email_verified_tier2_gotrue_scenarios(monkeypatch):
    """
    Unit tests for Tier 2 authoritative GoTrue verification:
    - Confirmed email via GoTrue email_confirmed_at
    - Confirmed email via GoTrue confirmed_at
    - Unconfirmed email (null timestamp) -> returns False
    - Subject mismatch between GoTrue and token -> returns False
    - Provider error (500, 401) -> returns False
    - Malformed response -> returns False
    - Timeout -> returns False (fail closed)
    - Client network error -> returns False (fail closed)
    """
    import httpx

    from app.core.security import is_supabase_email_verified

    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "SUPABASE_ANON_KEY", "test-anon-key")

    uid = "test-uid-gotrue-001"
    claims = {
        "sub": uid,
        "email": "user@test.com",
        "aud": "authenticated",
        "app_metadata": {"provider": "email"},
    }
    dummy_token = "dummy.jwt.token"

    # 1. Confirmed via email_confirmed_at
    def mock_confirmed_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == f"Bearer {dummy_token}"
        assert request.headers["apikey"] == "test-anon-key"
        return httpx.Response(
            200,
            json={
                "id": uid,
                "email": "user@test.com",
                "email_confirmed_at": "2026-10-29T10:00:00Z",
                "confirmed_at": "2026-10-29T10:00:00Z",
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(mock_confirmed_handler))
    assert is_supabase_email_verified(claims, token=dummy_token, http_client=client) is True

    # 2. Confirmed via confirmed_at only
    def mock_confirmed_at_only_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": uid,
                "email": "user@test.com",
                "email_confirmed_at": None,
                "confirmed_at": "2026-10-29T10:00:00Z",
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(mock_confirmed_at_only_handler))
    assert is_supabase_email_verified(claims, token=dummy_token, http_client=client) is True

    # 3. Unconfirmed email (null timestamps)
    def mock_unconfirmed_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": uid,
                "email": "user@test.com",
                "email_confirmed_at": None,
                "confirmed_at": None,
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(mock_unconfirmed_handler))
    assert is_supabase_email_verified(claims, token=dummy_token, http_client=client) is False

    # 4. Subject mismatch: GoTrue returns different user id
    def mock_mismatch_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "impostor-uid-999",
                "email": "user@test.com",
                "email_confirmed_at": "2026-10-29T10:00:00Z",
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(mock_mismatch_handler))
    assert is_supabase_email_verified(claims, token=dummy_token, http_client=client) is False

    # 5. Provider error (500 Internal Server Error)
    def mock_500_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Internal Server Error")

    client = httpx.Client(transport=httpx.MockTransport(mock_500_handler))
    assert is_supabase_email_verified(claims, token=dummy_token, http_client=client) is False

    # 6. Provider error (401 Unauthorized from GoTrue)
    def mock_401_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": "Invalid JWT"})

    client = httpx.Client(transport=httpx.MockTransport(mock_401_handler))
    assert is_supabase_email_verified(claims, token=dummy_token, http_client=client) is False

    # 7. Malformed non-JSON response
    def mock_malformed_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<not>json</xml>")

    client = httpx.Client(transport=httpx.MockTransport(mock_malformed_handler))
    assert is_supabase_email_verified(claims, token=dummy_token, http_client=client) is False

    # 8. Timeout exception -> fail closed
    def mock_timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("Connection timed out")

    client = httpx.Client(transport=httpx.MockTransport(mock_timeout_handler))
    assert is_supabase_email_verified(claims, token=dummy_token, http_client=client) is False

    # 9. Request / network error -> fail closed
    def mock_network_error_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    client = httpx.Client(transport=httpx.MockTransport(mock_network_error_handler))
    assert is_supabase_email_verified(claims, token=dummy_token, http_client=client) is False

    # 10. Missing token or missing SUPABASE_URL -> fail closed
    assert is_supabase_email_verified(claims, token=None) is False
    monkeypatch.setattr(settings, "SUPABASE_URL", "")
    assert is_supabase_email_verified(claims, token=dummy_token) is False
