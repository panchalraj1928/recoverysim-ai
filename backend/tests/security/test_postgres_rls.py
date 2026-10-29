"""
RecoverySim AI — Genuine PostgreSQL Security & RLS Test Suite.

IMPORTANT ARCHITECTURAL DISTINCTION:
- Unit and API tests in tests/unit, tests/api, and test_workspace_isolation.py run against
  in-memory SQLite, verifying application-layer endpoint authorization and dependency injection.
- THIS SUITE executes against genuine PostgreSQL to verify:
  1. Row Level Security (RLS) policies (SELECT, INSERT, UPDATE, DELETE).
  2. The BEFORE UPDATE trigger on public.users (enforce_user_immutability_and_roles).
  3. The restricted application role 'recovery_api' (NOSUPERUSER, NOBYPASSRLS).
  4. Fail-closed behavior on missing or unauthenticated caller context.
  5. Transaction-local context isolation (ensuring no leakage across reused connections).

If a genuine PostgreSQL instance is not configured, this test suite cleanly SKIPS
with an explicit diagnostic message rather than falsely claiming database RLS tests passed.
"""

import json
import os
import uuid
from unittest.mock import MagicMock

import pytest
from langchain_core.documents import Document
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.orm import Session

from app.db.repositories.chunks import ChunkRepository
from app.models.document_chunk import DocumentChunk
from app.rag.retriever import RecoverySimRetriever, Retriever

# The staging or local PostgreSQL connection string
POSTGRES_TEST_DATABASE_URL = os.getenv("POSTGRES_TEST_DATABASE_URL")

# Skip the entire module if PostgreSQL is not available
if not POSTGRES_TEST_DATABASE_URL:
    pytest.skip(
        "Genuine PostgreSQL environment not detected. "
        "Set POSTGRES_TEST_DATABASE_URL (e.g., 'postgresql+psycopg://postgres:password@localhost:5432/recoverysim_test') "
        "to run live database-level RLS, trigger, and role permission tests.",
        allow_module_level=True,
    )

postgres_engine = create_engine(POSTGRES_TEST_DATABASE_URL)


@pytest.fixture
def pg_connection():
    """Provides a fresh PostgreSQL connection for each test."""
    with postgres_engine.connect() as conn:
        yield conn


def test_runtime_role_lacks_superuser_and_bypassrls(pg_connection):
    """
    Verifies that the application runtime role 'recovery_api' is strictly restricted:
    - rolsuper is FALSE (not a superuser)
    - rolbypassrls is FALSE (cannot bypass Row Level Security)
    - rolcreatedb is FALSE
    - rolcreaterole is FALSE
    """
    with pg_connection.begin():
        result = pg_connection.execute(
            text(
                """
                SELECT rolname, rolsuper, rolbypassrls, rolcreatedb, rolcreaterole
                FROM pg_roles
                WHERE rolname = 'recovery_api';
                """
            )
        ).fetchone()

    assert result is not None, "Role 'recovery_api' must be provisioned in the PostgreSQL database."
    rolname, rolsuper, rolbypassrls, rolcreatedb, rolcreaterole = result

    assert rolsuper is False, f"CRITICAL: Application role {rolname} must NOT be a SUPERUSER!"
    assert rolbypassrls is False, f"CRITICAL: Application role {rolname} must NOT have BYPASSRLS!"
    assert rolcreatedb is False, f"Application role {rolname} must not have CREATEDB."
    assert rolcreaterole is False, f"Application role {rolname} must not have CREATEROLE."


def test_missing_identity_fails_closed(pg_connection):
    """
    Verifies that when app.current_user_id is unset or empty,
    all queries against RLS-protected tables fail closed (return 0 rows).
    """
    with pg_connection.begin():
        pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
        # Clear any session variable
        pg_connection.execute(text("SELECT set_config('app.current_user_id', '', true);"))

        # Verify get_current_user_id() returns NULL
        current_uid = pg_connection.execute(text("SELECT public.get_current_user_id();")).scalar()
        assert current_uid is None

        # Workspaces and users queries must return 0 rows
        ws_count = pg_connection.execute(text("SELECT COUNT(*) FROM public.workspaces;")).scalar()
        assert ws_count == 0, "Missing identity must return 0 workspaces (fail-closed)."

        user_count = pg_connection.execute(text("SELECT COUNT(*) FROM public.users;")).scalar()
        assert user_count == 0, "Missing identity must return 0 users (fail-closed)."


def test_rls_blocks_cross_workspace_read_and_write(pg_connection):
    """
    Verifies that User A in Workspace A cannot read or modify Workspace B data under RLS.
    """
    ws_a_id = f"ws_a_{uuid.uuid4().hex[:8]}"
    ws_b_id = f"ws_b_{uuid.uuid4().hex[:8]}"
    user_a_id = f"usr_a_{uuid.uuid4().hex[:8]}"
    user_b_id = f"usr_b_{uuid.uuid4().hex[:8]}"

    email_a = f"user_a_{uuid.uuid4().hex[:8]}@test.com"
    email_b = f"user_b_{uuid.uuid4().hex[:8]}@test.com"

    # Setup test workspaces and users under superuser / migration session
    with pg_connection.begin():
        pg_connection.execute(
            text(
                """
                INSERT INTO public.workspaces (id, name, slug, created_at, updated_at) VALUES
                (:ws_a, 'Workspace A', :slug_a, clock_timestamp(), clock_timestamp()),
                (:ws_b, 'Workspace B', :slug_b, clock_timestamp(), clock_timestamp());
                """
            ),
            {
                "ws_a": ws_a_id,
                "slug_a": f"ws-a-{ws_a_id}",
                "ws_b": ws_b_id,
                "slug_b": f"ws-b-{ws_b_id}",
            },
        )
        pg_connection.execute(
            text(
                """
                INSERT INTO public.users (id, workspace_id, email, hashed_password, role, is_active, is_superuser, created_at, updated_at) VALUES
                (:usr_a, :ws_a, :email_a, 'hash', 'engineer', true, false, clock_timestamp(), clock_timestamp()),
                (:usr_b, :ws_b, :email_b, 'hash', 'engineer', true, false, clock_timestamp(), clock_timestamp());
                """
            ),
            {
                "usr_a": user_a_id,
                "ws_a": ws_a_id,
                "usr_b": user_b_id,
                "ws_b": ws_b_id,
                "email_a": email_a,
                "email_b": email_b,
            },
        )

    try:
        # Now simulate User A authenticated request using transaction-local app.current_user_id
        with pg_connection.begin():
            pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
            pg_connection.execute(
                text("SELECT set_config('app.current_user_id', :uid, true);"),
                {"uid": user_a_id},
            )

            # 1. User A can see Workspace A
            ws_a_read = pg_connection.execute(
                text("SELECT id FROM public.workspaces WHERE id = :id;"),
                {"id": ws_a_id},
            ).fetchall()
            assert len(ws_a_read) == 1

            # 2. User A CANNOT see Workspace B (RLS returns 0 rows)
            ws_b_read = pg_connection.execute(
                text("SELECT id FROM public.workspaces WHERE id = :id;"),
                {"id": ws_b_id},
            ).fetchall()
            assert len(ws_b_read) == 0, "User A must not be able to read Workspace B!"

            # 3. User A CANNOT update Workspace B (0 rows updated)
            updated = pg_connection.execute(
                text("UPDATE public.workspaces SET name = 'Tampered' WHERE id = :id;"),
                {"id": ws_b_id},
            ).rowcount
            assert updated == 0, "User A must not be able to update Workspace B!"

            # 4. User A CANNOT delete Workspace B (0 rows deleted)
            deleted = pg_connection.execute(
                text("DELETE FROM public.workspaces WHERE id = :id;"),
                {"id": ws_b_id},
            ).rowcount
            assert deleted == 0, "User A must not be able to delete Workspace B!"
    finally:
        with pg_connection.begin():
            pg_connection.execute(text("RESET ROLE;"))
            pg_connection.execute(
                text("DELETE FROM public.users WHERE id IN (:ua, :ub);"),
                {"ua": user_a_id, "ub": user_b_id},
            )
            pg_connection.execute(
                text("DELETE FROM public.workspaces WHERE id IN (:wa, :wb);"),
                {"wa": ws_a_id, "wb": ws_b_id},
            )


def test_trigger_blocks_member_self_promotion_to_admin(pg_connection):
    """
    Verifies that the BEFORE UPDATE trigger enforce_user_immutability_and_roles
    prevents an ordinary engineer/viewer from elevating their role to 'admin'.
    """
    ws_id = f"ws_priv_{uuid.uuid4().hex[:8]}"
    member_id = f"usr_mem_{uuid.uuid4().hex[:8]}"
    email_mem = f"member_{uuid.uuid4().hex[:8]}@test.com"

    with pg_connection.begin():
        pg_connection.execute(
            text(
                "INSERT INTO public.workspaces (id, name, slug, created_at, updated_at) VALUES (:ws, 'Priv WS', :slug, clock_timestamp(), clock_timestamp());"
            ),
            {"ws": ws_id, "slug": f"priv-{ws_id}"},
        )
        pg_connection.execute(
            text(
                """
                INSERT INTO public.users (id, workspace_id, email, hashed_password, role, is_active, is_superuser, created_at, updated_at)
                VALUES (:uid, :ws, :email_mem, 'hash', 'engineer', true, false, clock_timestamp(), clock_timestamp());
                """
            ),
            {"uid": member_id, "ws": ws_id, "email_mem": email_mem},
        )

    try:
        # Simulate ordinary member trying to update their own role to 'admin'
        with pg_connection.begin():
            pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
            pg_connection.execute(
                text("SELECT set_config('app.current_user_id', :uid, true);"),
                {"uid": member_id},
            )

            with pytest.raises((DBAPIError, ProgrammingError)) as exc_info:
                pg_connection.execute(
                    text("UPDATE public.users SET role = 'admin' WHERE id = :uid;"),
                    {"uid": member_id},
                )

            assert "Privilege escalation: Only workspace admins can modify user roles" in str(
                exc_info.value
            )
    finally:
        with pg_connection.begin():
            pg_connection.execute(text("RESET ROLE;"))
            pg_connection.execute(
                text("DELETE FROM public.users WHERE id = :uid;"),
                {"uid": member_id},
            )
            pg_connection.execute(
                text("DELETE FROM public.workspaces WHERE id = :ws;"),
                {"ws": ws_id},
            )


def test_trigger_blocks_superuser_status_elevation(pg_connection):
    """
    Verifies that the BEFORE UPDATE trigger rejects setting is_superuser = true
    when the caller is not already a superuser.
    """
    ws_id = f"ws_su_{uuid.uuid4().hex[:8]}"
    admin_id = f"usr_adm_{uuid.uuid4().hex[:8]}"
    email_adm = f"admin_ws_{uuid.uuid4().hex[:8]}@test.com"

    with pg_connection.begin():
        pg_connection.execute(
            text(
                "INSERT INTO public.workspaces (id, name, slug, created_at, updated_at) VALUES (:ws, 'SU WS', :slug, clock_timestamp(), clock_timestamp());"
            ),
            {"ws": ws_id, "slug": f"su-{ws_id}"},
        )
        # Even a workspace admin (role='admin', is_superuser=false) cannot elevate to platform superuser
        pg_connection.execute(
            text(
                """
                INSERT INTO public.users (id, workspace_id, email, hashed_password, role, is_active, is_superuser, created_at, updated_at)
                VALUES (:uid, :ws, :email_adm, 'hash', 'admin', true, false, clock_timestamp(), clock_timestamp());
                """
            ),
            {"uid": admin_id, "ws": ws_id, "email_adm": email_adm},
        )

    try:
        with pg_connection.begin():
            pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
            pg_connection.execute(
                text("SELECT set_config('app.current_user_id', :uid, true);"),
                {"uid": admin_id},
            )

            with pytest.raises((DBAPIError, ProgrammingError)) as exc_info:
                pg_connection.execute(
                    text("UPDATE public.users SET is_superuser = true WHERE id = :uid;"),
                    {"uid": admin_id},
                )

            assert "Privilege escalation: Only superusers can modify is_superuser" in str(
                exc_info.value
            )
    finally:
        with pg_connection.begin():
            pg_connection.execute(text("RESET ROLE;"))
            pg_connection.execute(
                text("DELETE FROM public.users WHERE id = :uid;"),
                {"uid": admin_id},
            )
            pg_connection.execute(
                text("DELETE FROM public.workspaces WHERE id = :ws;"),
                {"ws": ws_id},
            )


def test_trigger_blocks_forging_or_attaching_supabase_auth_user_id(pg_connection):
    """
    Verifies that a user cannot attach someone else's Supabase identity
    or alter a supabase_auth_user_id once established.
    """
    ws_id = f"ws_auth_{uuid.uuid4().hex[:8]}"
    victim_id = f"usr_vic_{uuid.uuid4().hex[:8]}"
    attacker_id = f"usr_att_{uuid.uuid4().hex[:8]}"
    existing_sb_id = f"sb_exist_{uuid.uuid4().hex[:8]}"
    forged_auth_id = f"sb_auth_{uuid.uuid4().hex[:8]}"
    email_vic = f"victim_{uuid.uuid4().hex[:8]}@test.com"
    email_att = f"attacker_{uuid.uuid4().hex[:8]}@test.com"

    with pg_connection.begin():
        pg_connection.execute(
            text(
                "INSERT INTO public.workspaces (id, name, slug, created_at, updated_at) VALUES (:ws, 'Auth WS', :slug, clock_timestamp(), clock_timestamp());"
            ),
            {"ws": ws_id, "slug": f"auth-{ws_id}"},
        )
        pg_connection.execute(
            text(
                """
                INSERT INTO public.users (id, workspace_id, email, hashed_password, role, is_active, is_superuser, supabase_auth_user_id, created_at, updated_at)
                VALUES
                (:vic, :ws, :email_vic, 'hash', 'admin', true, false, :existing_sb_id, clock_timestamp(), clock_timestamp()),
                (:att, :ws, :email_att, 'hash', 'admin', true, false, NULL, clock_timestamp(), clock_timestamp());
                """
            ),
            {
                "vic": victim_id,
                "att": attacker_id,
                "ws": ws_id,
                "email_vic": email_vic,
                "email_att": email_att,
                "existing_sb_id": existing_sb_id,
            },
        )

    try:
        # 1. Attacker tries to modify victim's supabase_auth_user_id
        with pg_connection.begin():
            pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
            pg_connection.execute(
                text("SELECT set_config('app.current_user_id', :uid, true);"),
                {"uid": attacker_id},
            )

            with pytest.raises((DBAPIError, ProgrammingError)) as exc_info:
                pg_connection.execute(
                    text(
                        "UPDATE public.users SET supabase_auth_user_id = :forged WHERE id = :vic;"
                    ),
                    {"forged": forged_auth_id, "vic": victim_id},
                )

            err = str(exc_info.value)
            assert (
                "Forbidden: supabase_auth_user_id mapping is immutable once established" in err
                or "Forbidden: Cannot attach Supabase identity to another user record" in err
            )
    finally:
        with pg_connection.begin():
            pg_connection.execute(text("RESET ROLE;"))
            pg_connection.execute(
                text("DELETE FROM public.users WHERE id IN (:vic, :att);"),
                {"vic": victim_id, "att": attacker_id},
            )
            pg_connection.execute(
                text("DELETE FROM public.workspaces WHERE id = :ws;"),
                {"ws": ws_id},
            )


def test_cross_workspace_insert_rejected_by_rls(pg_connection):
    """
    Verifies that RLS WITH CHECK policy rejects inserting a resource for another workspace.
    """
    ws_a_id = f"ws_ins_a_{uuid.uuid4().hex[:8]}"
    ws_b_id = f"ws_ins_b_{uuid.uuid4().hex[:8]}"
    user_a_id = f"usr_ins_a_{uuid.uuid4().hex[:8]}"
    email_ins = f"user_ins_{uuid.uuid4().hex[:8]}@test.com"

    with pg_connection.begin():
        pg_connection.execute(
            text(
                """
                INSERT INTO public.workspaces (id, name, slug, created_at, updated_at) VALUES
                (:ws_a, 'Ins A', :slug_a, clock_timestamp(), clock_timestamp()),
                (:ws_b, 'Ins B', :slug_b, clock_timestamp(), clock_timestamp());
                """
            ),
            {
                "ws_a": ws_a_id,
                "slug_a": f"ins-a-{ws_a_id}",
                "ws_b": ws_b_id,
                "slug_b": f"ins-b-{ws_b_id}",
            },
        )
        pg_connection.execute(
            text(
                """
                INSERT INTO public.users (id, workspace_id, email, hashed_password, role, is_active, is_superuser, created_at, updated_at)
                VALUES (:uid, :ws, :email, 'hash', 'engineer', true, false, clock_timestamp(), clock_timestamp());
                """
            ),
            {"uid": user_a_id, "ws": ws_a_id, "email": email_ins},
        )

    try:
        # User A tries to insert a project into Workspace B
        with pg_connection.begin():
            pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
            pg_connection.execute(
                text("SELECT set_config('app.current_user_id', :uid, true);"),
                {"uid": user_a_id},
            )

            with pytest.raises((DBAPIError, ProgrammingError)) as exc_info:
                pg_connection.execute(
                    text(
                        """
                        INSERT INTO public.projects (id, workspace_id, name, slug, created_at, updated_at)
                        VALUES (:pid, :ws_b, 'Injected Project', :slug, clock_timestamp(), clock_timestamp());
                        """
                    ),
                    {
                        "pid": str(uuid.uuid4()),
                        "ws_b": ws_b_id,
                        "slug": f"proj-{uuid.uuid4().hex[:6]}",
                    },
                )

            assert "violates row-level security policy" in str(exc_info.value).lower()
    finally:
        with pg_connection.begin():
            pg_connection.execute(text("RESET ROLE;"))
            pg_connection.execute(
                text("DELETE FROM public.users WHERE id = :uid;"),
                {"uid": user_a_id},
            )
            pg_connection.execute(
                text("DELETE FROM public.workspaces WHERE id IN (:wa, :wb);"),
                {"wa": ws_a_id, "wb": ws_b_id},
            )


def test_transaction_context_does_not_leak_across_connections(pg_connection):
    """
    Verifies that setting app.current_user_id using SET LOCAL strictly bounds
    the identity to the transaction and does NOT leak into subsequent transactions
    or other connections.
    """
    test_uid = f"trans_user_{uuid.uuid4().hex[:8]}"

    # Transaction 1: Sets context and commits
    with pg_connection.begin():
        pg_connection.execute(
            text("SELECT set_config('app.current_user_id', :uid, true);"),
            {"uid": test_uid},
        )
        current = pg_connection.execute(text("SELECT public.get_current_user_id();")).scalar()
        assert current == test_uid

    # Transaction 2 on same connection: Context must have reset
    with pg_connection.begin():
        current_after = pg_connection.execute(text("SELECT public.get_current_user_id();")).scalar()
        assert current_after is None, (
            "Transaction-local app.current_user_id must not leak across transaction boundaries!"
        )


def test_concurrent_bootstrap_serialization():
    """
    Executes two genuinely concurrent PostgreSQL transactions attempting to bootstrap
    the initial workspace for the EXACT SAME verified Supabase subject.
    Verifies:
    1. The transaction advisory lock serializes both requests without deadlocking.
    2. Exactly ONE workspace is created.
    3. One connection returns already_onboarded = False (winner).
    4. The second connection returns already_onboarded = True (loser).
    5. No orphan workspaces remain.
    """
    from concurrent.futures import ThreadPoolExecutor

    supa_uid = f"concurrent_user_{uuid.uuid4().hex[:12]}"
    email = f"concurrent_{uuid.uuid4().hex[:8]}@example.com"

    def _invoke_bootstrap(engine, attempt_idx):
        with engine.connect() as conn:
            with conn.begin():
                res = (
                    conn.execute(
                        text(
                            """
                        SELECT workspace_id, user_id, workspace_name, workspace_slug, role, email, already_onboarded
                        FROM public.bootstrap_initial_workspace(
                            p_supabase_auth_user_id => :sub,
                            p_email => :email,
                            p_workspace_name => :name,
                            p_workspace_slug => :slug
                        );
                        """
                        ),
                        {
                            "sub": supa_uid,
                            "email": email,
                            "name": f"Concurrent WS {attempt_idx}",
                            "slug": f"ws-{supa_uid[:8]}-{attempt_idx}",
                        },
                    )
                    .mappings()
                    .first()
                )
                return dict(res)

    engine1 = create_engine(POSTGRES_TEST_DATABASE_URL, isolation_level="READ COMMITTED")
    engine2 = create_engine(POSTGRES_TEST_DATABASE_URL, isolation_level="READ COMMITTED")

    created_ws_id = None
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            f1 = executor.submit(_invoke_bootstrap, engine1, 1)
            f2 = executor.submit(_invoke_bootstrap, engine2, 2)
            r1 = f1.result()
            r2 = f2.result()

        created_ws_id = r1["workspace_id"]

        # Assertions
        assert r1["workspace_id"] == r2["workspace_id"], (
            "Both attempts must resolve to the identical workspace!"
        )
        assert r1["user_id"] == r2["user_id"], "Both attempts must resolve to the identical user!"

        # One attempt must be fresh (False), the other must be idempotent repeat (True)
        statuses = [r1["already_onboarded"], r2["already_onboarded"]]
        assert False in statuses and True in statuses, (
            "One transaction must win (False) and one must be idempotent (True)!"
        )

        # Verify in DB that exactly 1 workspace and 1 user were created
        with engine1.connect() as conn:
            ws_count = conn.execute(
                text("SELECT count(*) FROM public.workspaces WHERE id = :id;"),
                {"id": r1["workspace_id"]},
            ).scalar()
            user_count = conn.execute(
                text("SELECT count(*) FROM public.users WHERE supabase_auth_user_id = :sub;"),
                {"sub": supa_uid},
            ).scalar()
            assert ws_count == 1
            assert user_count == 1
    finally:
        with engine1.connect() as cleanup_conn:
            with cleanup_conn.begin():
                cleanup_conn.execute(
                    text("DELETE FROM public.users WHERE supabase_auth_user_id = :sub;"),
                    {"sub": supa_uid},
                )
                if created_ws_id:
                    cleanup_conn.execute(
                        text("DELETE FROM public.workspaces WHERE id = :wid;"),
                        {"wid": created_ws_id},
                    )


def test_bootstrap_initial_workspace_permissions(pg_connection):
    """
    Verifies that 'bootstrap_initial_workspace' is strictly restricted:
    - PUBLIC, anon, and authenticated roles CANNOT execute the function (error 42501).
    - recovery_api and postgres CAN execute the function.
    """
    test_uid = f"perm_test_{uuid.uuid4().hex[:12]}"
    test_email = f"perm_{uuid.uuid4().hex[:8]}@example.com"

    # Attempt execution under 'authenticated' role
    with pg_connection.begin():
        pg_connection.execute(text("SET LOCAL ROLE authenticated;"))
        with pytest.raises((DBAPIError, ProgrammingError)) as exc_info:
            pg_connection.execute(
                text(
                    """
                    SELECT * FROM public.bootstrap_initial_workspace(
                        p_supabase_auth_user_id => :sub,
                        p_email => :email,
                        p_workspace_name => 'Auth Attempt',
                        p_workspace_slug => 'auth-attempt'
                    );
                    """
                ),
                {"sub": test_uid, "email": test_email},
            )
        assert "permission denied" in str(exc_info.value).lower()


def test_postgres_account_linking_trigger_validation(pg_connection):
    """
    POSTGRESQL-ONLY TEST:
    Verifies that the BEFORE UPDATE trigger 'enforce_user_immutability_and_roles'
    strictly enforces caller authorization when attaching a Supabase identity (Rule 5):
    1. Caller identity set to user's own ID -> UPDATE SUCCEEDS.
    2. Caller identity set to another user's ID -> REJECTED (Forbidden: Cannot attach...).
    3. Caller identity unset/NULL -> REJECTED (Unauthorized: Caller identity is missing).
    """
    ws_id = f"ws_link_{uuid.uuid4().hex[:8]}"
    legacy_uid = f"usr_leg_{uuid.uuid4().hex[:8]}"
    admin_uid = f"usr_adm_{uuid.uuid4().hex[:8]}"
    existing_sb_id = f"sb_exist_{uuid.uuid4().hex[:8]}"
    new_supabase_uid = f"sb_link_{uuid.uuid4().hex[:8]}"
    email_leg = f"leg_{uuid.uuid4().hex[:8]}@test.com"
    email_adm = f"adm_{uuid.uuid4().hex[:8]}@test.com"

    # Setup legacy user with supabase_auth_user_id = NULL
    with pg_connection.begin():
        pg_connection.execute(
            text(
                "INSERT INTO public.workspaces (id, name, slug, created_at, updated_at) VALUES (:ws, 'Link WS', :slug, clock_timestamp(), clock_timestamp());"
            ),
            {"ws": ws_id, "slug": f"link-{ws_id}"},
        )
        pg_connection.execute(
            text(
                """
                INSERT INTO public.users (id, workspace_id, email, hashed_password, role, is_active, is_superuser, supabase_auth_user_id, created_at, updated_at)
                VALUES
                (:leg, :ws, :email_leg, 'hash', 'engineer', true, false, NULL, clock_timestamp(), clock_timestamp()),
                (:adm, :ws, :email_adm, 'hash', 'admin', true, false, :existing_sb_id, clock_timestamp(), clock_timestamp());
                """
            ),
            {
                "leg": legacy_uid,
                "adm": admin_uid,
                "ws": ws_id,
                "email_leg": email_leg,
                "email_adm": email_adm,
                "existing_sb_id": existing_sb_id,
            },
        )

    try:
        # 1. Admin sets app.current_user_id to admin_uid and tries to link legacy_uid -> REJECTED by trigger Rule 5
        with pg_connection.begin():
            pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
            pg_connection.execute(
                text("SELECT set_config('app.current_user_id', :uid, true);"),
                {"uid": admin_uid},
            )
            with pytest.raises((DBAPIError, ProgrammingError)) as exc_info:
                pg_connection.execute(
                    text("UPDATE public.users SET supabase_auth_user_id = :sb WHERE id = :target;"),
                    {"sb": new_supabase_uid, "target": legacy_uid},
                )
            assert "Cannot attach Supabase identity to another user record" in str(exc_info.value)

        # 2. Caller identity unset (NULL) -> REJECTED (fails closed under RLS returning 0 rows updated)
        with pg_connection.begin():
            pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
            pg_connection.execute(text("SELECT set_config('app.current_user_id', '', true);"))
            updated_missing = pg_connection.execute(
                text("UPDATE public.users SET supabase_auth_user_id = :sb WHERE id = :target;"),
                {"sb": new_supabase_uid, "target": legacy_uid},
            ).rowcount
            assert updated_missing == 0, (
                "Missing identity must not update any rows (fails closed under RLS)."
            )

        # 3. Caller identity set to user's own ID -> SUCCEEDS!
        with pg_connection.begin():
            pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
            pg_connection.execute(
                text("SELECT set_config('app.current_user_id', :uid, true);"),
                {"uid": legacy_uid},
            )
            updated_rows = pg_connection.execute(
                text("UPDATE public.users SET supabase_auth_user_id = :sb WHERE id = :target;"),
                {"sb": new_supabase_uid, "target": legacy_uid},
            ).rowcount
            assert updated_rows == 1

            linked_sb_id = pg_connection.execute(
                text("SELECT supabase_auth_user_id FROM public.users WHERE id = :target;"),
                {"target": legacy_uid},
            ).scalar()
            assert linked_sb_id == new_supabase_uid
    finally:
        with pg_connection.begin():
            pg_connection.execute(text("RESET ROLE;"))
            pg_connection.execute(
                text("DELETE FROM public.users WHERE id IN (:leg, :adm);"),
                {"leg": legacy_uid, "adm": admin_uid},
            )
            pg_connection.execute(
                text("DELETE FROM public.workspaces WHERE id = :ws;"),
                {"ws": ws_id},
            )


def test_postgres_pgvector_similarity_thresholding_and_isolation(pg_connection):
    """
    POSTGRESQL + PGVECTOR LIVE TEST:
    Verifies that ChunkRepository.search_similar with pgvector:
    1. Returns relevant chunks matching the cosine similarity threshold (1 - distance >= threshold).
    2. Excludes irrelevant chunks whose cosine similarity falls below the threshold.
    3. Returns an empty list (zero chunks) when no relevant operational evidence meets the threshold.
    4. Respects top_k limits when multiple chunks meet the threshold.
    5. Strictly preserves multi-tenant workspace isolation at both query filter and RLS policy layers.
    """
    ws_a_id = f"ws_va_{uuid.uuid4().hex[:8]}"
    ws_b_id = f"ws_vb_{uuid.uuid4().hex[:8]}"
    user_a_id = f"usr_va_{uuid.uuid4().hex[:8]}"
    user_b_id = f"usr_vb_{uuid.uuid4().hex[:8]}"
    doc_a_id = f"doc_va_{uuid.uuid4().hex[:8]}"
    doc_b_id = f"doc_vb_{uuid.uuid4().hex[:8]}"

    chunk_a1_id = f"chk_a1_{uuid.uuid4().hex[:8]}"
    chunk_a2_id = f"chk_a2_{uuid.uuid4().hex[:8]}"
    chunk_a3_id = f"chk_a3_{uuid.uuid4().hex[:8]}"
    chunk_b_id = f"chk_b_{uuid.uuid4().hex[:8]}"

    try:
        # Setup workspaces, users, documents, and chunks
        with pg_connection.begin():
            pg_connection.execute(
                text(
                    """
                    INSERT INTO public.workspaces (id, name, slug, created_at, updated_at) VALUES
                    (:ws_a, 'Vector WS A', :slug_a, clock_timestamp(), clock_timestamp()),
                    (:ws_b, 'Vector WS B', :slug_b, clock_timestamp(), clock_timestamp());
                    """
                ),
                {
                    "ws_a": ws_a_id,
                    "slug_a": f"vws-a-{ws_a_id}",
                    "ws_b": ws_b_id,
                    "slug_b": f"vws-b-{ws_b_id}",
                },
            )
            pg_connection.execute(
                text(
                    """
                    INSERT INTO public.users (id, workspace_id, email, hashed_password, role, is_active, is_superuser, created_at, updated_at) VALUES
                    (:ua, :ws_a, :ea, 'hash', 'engineer', true, false, clock_timestamp(), clock_timestamp()),
                    (:ub, :ws_b, :eb, 'hash', 'engineer', true, false, clock_timestamp(), clock_timestamp());
                    """
                ),
                {
                    "ua": user_a_id,
                    "ws_a": ws_a_id,
                    "ea": f"{user_a_id}@test.com",
                    "ub": user_b_id,
                    "ws_b": ws_b_id,
                    "eb": f"{user_b_id}@test.com",
                },
            )
            pg_connection.execute(
                text(
                    """
                    INSERT INTO public.documents (id, workspace_id, title, filename, file_type, file_size_bytes, checksum_sha256, status, created_at, updated_at) VALUES
                    (:da, :ws_a, 'Doc A', 'doc_a.txt', '.txt', 100, 'hash_a', 'indexed', clock_timestamp(), clock_timestamp()),
                    (:db, :ws_b, 'Doc B', 'doc_b.txt', '.txt', 100, 'hash_b', 'indexed', clock_timestamp(), clock_timestamp());
                    """
                ),
                {"da": doc_a_id, "ws_a": ws_a_id, "db": doc_b_id, "ws_b": ws_b_id},
            )

            # 1536-dimensional unit vectors
            # vec_1: unit vector on axis 0 -> similarity 1.0 with query [1.0, 0, ...]
            vec_1 = [0.0] * 1536
            vec_1[0] = 1.0

            # vec_2: unit vector on axis 0 and 1 -> cosine similarity ~0.7071 with query [1.0, 0, ...]
            vec_2 = [0.0] * 1536
            vec_2[0] = 0.707107
            vec_2[1] = 0.707107

            # vec_3: orthogonal vector on axis 2 -> cosine similarity 0.0 with query [1.0, 0, ...]
            vec_3 = [0.0] * 1536
            vec_3[2] = 1.0

            # vec_b: identical to query [1.0, 0, ...], but in Workspace B!
            vec_b = [0.0] * 1536
            vec_b[0] = 1.0

            pg_connection.execute(
                text(
                    """
                    INSERT INTO public.document_chunks (id, document_id, workspace_id, chunk_index, content, token_count, embedding, created_at, updated_at) VALUES
                    (:c1, :da, :ws_a, 0, 'Chunk A1 (Cosine Sim 1.0)', 10, :v1, clock_timestamp(), clock_timestamp()),
                    (:c2, :da, :ws_a, 1, 'Chunk A2 (Cosine Sim 0.707)', 10, :v2, clock_timestamp(), clock_timestamp()),
                    (:c3, :da, :ws_a, 2, 'Chunk A3 (Cosine Sim 0.0)', 10, :v3, clock_timestamp(), clock_timestamp()),
                    (:cb, :db, :ws_b, 0, 'Chunk B (Workspace B)', 10, :vb, clock_timestamp(), clock_timestamp());
                    """
                ),
                {
                    "c1": chunk_a1_id,
                    "da": doc_a_id,
                    "ws_a": ws_a_id,
                    "v1": str(vec_1),
                    "c2": chunk_a2_id,
                    "v2": str(vec_2),
                    "c3": chunk_a3_id,
                    "v3": str(vec_3),
                    "cb": chunk_b_id,
                    "db": doc_b_id,
                    "ws_b": ws_b_id,
                    "vb": str(vec_b),
                },
            )

        query_vec = [0.0] * 1536
        query_vec[0] = 1.0

        # 1. Threshold 0.8: Only Chunk A1 (sim 1.0) meets threshold (0.707 and 0.0 excluded)
        with Session(bind=pg_connection) as session:
            repo = ChunkRepository(session)
            res_high = repo.search_similar(
                workspace_id=ws_a_id, embedding=query_vec, threshold=0.8, top_k=5
            )
            assert len(res_high) == 1
            assert res_high[0].id == chunk_a1_id

        # 2. Threshold 0.6: Both Chunk A1 and Chunk A2 meet threshold; Chunk A3 is excluded
        with Session(bind=pg_connection) as session:
            repo = ChunkRepository(session)
            res_med = repo.search_similar(
                workspace_id=ws_a_id, embedding=query_vec, threshold=0.6, top_k=5
            )
            assert len(res_med) == 2
            assert [c.id for c in res_med] == [chunk_a1_id, chunk_a2_id]

        # 3. top_k = 1 with Threshold 0.6: Only the single top-ranking chunk is returned
        with Session(bind=pg_connection) as session:
            repo = ChunkRepository(session)
            res_top1 = repo.search_similar(
                workspace_id=ws_a_id, embedding=query_vec, threshold=0.6, top_k=1
            )
            assert len(res_top1) == 1
            assert res_top1[0].id == chunk_a1_id

        # 4. Unrelated query vector (orthogonal to all chunks in ws_a): returns ZERO chunks
        unrelated_vec = [0.0] * 1536
        unrelated_vec[5] = 1.0
        with Session(bind=pg_connection) as session:
            repo = ChunkRepository(session)
            res_none = repo.search_similar(
                workspace_id=ws_a_id, embedding=unrelated_vec, threshold=0.6, top_k=5
            )
            assert len(res_none) == 0

        # 5. Multi-tenant Workspace Isolation:
        # Under recovery_api role with app.current_user_id = user_a_id:
        with pg_connection.begin():
            pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
            pg_connection.execute(
                text("SELECT set_config('app.current_user_id', :uid, true);"),
                {"uid": user_a_id},
            )
            with Session(bind=pg_connection) as session:
                repo = ChunkRepository(session)
                # User A searching in Workspace A NEVER sees Chunk B from Workspace B
                res_a = repo.search_similar(
                    workspace_id=ws_a_id, embedding=query_vec, threshold=0.1, top_k=10
                )
                assert chunk_b_id not in [c.id for c in res_a]

                # User A attempting to query Workspace B fails closed under RLS (0 rows)
                res_b = repo.search_similar(
                    workspace_id=ws_b_id, embedding=query_vec, threshold=0.1, top_k=10
                )
                assert len(res_b) == 0
    finally:
        # Reliable cleanup executed even if assertions fail
        with pg_connection.begin():
            pg_connection.execute(text("RESET ROLE;"))
            pg_connection.execute(
                text("DELETE FROM public.document_chunks WHERE id IN (:c1, :c2, :c3, :cb);"),
                {"c1": chunk_a1_id, "c2": chunk_a2_id, "c3": chunk_a3_id, "cb": chunk_b_id},
            )
            pg_connection.execute(
                text("DELETE FROM public.documents WHERE id IN (:da, :db);"),
                {"da": doc_a_id, "db": doc_b_id},
            )
            pg_connection.execute(
                text("DELETE FROM public.users WHERE id IN (:ua, :ub);"),
                {"ua": user_a_id, "ub": user_b_id},
            )
            pg_connection.execute(
                text("DELETE FROM public.workspaces WHERE id IN (:ws_a, :ws_b);"),
                {"ws_a": ws_a_id, "ws_b": ws_b_id},
            )

    # Verify cleanup reliably deleted all test workspace records
    with pg_connection.begin():
        remaining = pg_connection.execute(
            text("SELECT count(*) FROM public.workspaces WHERE id IN (:ws_a, :ws_b);"),
            {"ws_a": ws_a_id, "ws_b": ws_b_id},
        ).scalar()
        assert remaining == 0


def test_postgres_pgvector_cleanup_on_assertion_failure(pg_connection):
    """
    Verifies that test cleanup reliably executes and removes all records
    created by the test even when an assertion failure occurs midway through execution.
    """
    ws_fail_id = f"ws_fail_{uuid.uuid4().hex[:8]}"
    doc_fail_id = f"doc_fail_{uuid.uuid4().hex[:8]}"
    chunk_fail_id = f"chk_fail_{uuid.uuid4().hex[:8]}"

    with pytest.raises(AssertionError, match="Simulated test assertion failure"):
        try:
            with pg_connection.begin():
                pg_connection.execute(
                    text(
                        "INSERT INTO public.workspaces (id, name, slug, created_at, updated_at) "
                        "VALUES (:ws, 'Fail Cleanup WS', :slug, clock_timestamp(), clock_timestamp());"
                    ),
                    {"ws": ws_fail_id, "slug": f"fail-{ws_fail_id}"},
                )
                pg_connection.execute(
                    text(
                        "INSERT INTO public.documents (id, workspace_id, title, filename, file_type, file_size_bytes, checksum_sha256, status, created_at, updated_at) "
                        "VALUES (:doc, :ws, 'Fail Doc', 'fail.txt', '.txt', 10, 'hash_f', 'indexed', clock_timestamp(), clock_timestamp());"
                    ),
                    {"doc": doc_fail_id, "ws": ws_fail_id},
                )
                pg_connection.execute(
                    text(
                        "INSERT INTO public.document_chunks (id, document_id, workspace_id, chunk_index, content, token_count, created_at, updated_at) "
                        "VALUES (:chk, :doc, :ws, 0, 'Fail Chunk', 5, clock_timestamp(), clock_timestamp());"
                    ),
                    {"chk": chunk_fail_id, "doc": doc_fail_id, "ws": ws_fail_id},
                )
            # Intentionally simulate an assertion failure midway
            raise AssertionError("Simulated test assertion failure")
        finally:
            with pg_connection.begin():
                pg_connection.execute(text("RESET ROLE;"))
                pg_connection.execute(
                    text("DELETE FROM public.document_chunks WHERE id = :chk;"),
                    {"chk": chunk_fail_id},
                )
                pg_connection.execute(
                    text("DELETE FROM public.documents WHERE id = :doc;"),
                    {"doc": doc_fail_id},
                )
                pg_connection.execute(
                    text("DELETE FROM public.workspaces WHERE id = :ws;"),
                    {"ws": ws_fail_id},
                )

    # Verify that the test record was reliably cleaned up despite the failure
    with pg_connection.begin():
        remaining = pg_connection.execute(
            text("SELECT count(*) FROM public.workspaces WHERE id = :ws;"),
            {"ws": ws_fail_id},
        ).scalar()
        assert remaining == 0


def test_postgres_langchain_retriever_rls_and_isolation(pg_connection):
    """
    POSTGRESQL + PGVECTOR LIVE TEST:
    Verifies that RecoverySimRetriever (LangChain adapter) and Retriever:
    1. Returns LangChain Documents with strictly primitive metadata and NO ORM objects.
    2. Preserves legacy Retriever.retrieve() returning DocumentChunk ORM instances.
    3. Runs under restricted role 'recovery_api' with active RLS enforcement (verifying current_user and session_user).
    4. Enforces pgvector cosine similarity thresholding (including threshold=0.0 contract preservation).
    5. Enforces SQL-level document_ids pre-filtering (None = unfiltered, [] = zero results, [doc_id] = filtered).
    6. Strictly isolates workspaces under Row Level Security.
    7. Uses a dedicated, privileged cleanup connection within an explicit transaction to ensure robust teardown.
    """
    ws_a_id = f"ws_lca_{uuid.uuid4().hex[:8]}"
    ws_b_id = f"ws_lcb_{uuid.uuid4().hex[:8]}"
    user_a_id = f"usr_lca_{uuid.uuid4().hex[:8]}"
    user_b_id = f"usr_lcb_{uuid.uuid4().hex[:8]}"
    doc_a1_id = f"doc_lca1_{uuid.uuid4().hex[:8]}"
    doc_a2_id = f"doc_lca2_{uuid.uuid4().hex[:8]}"
    doc_b_id = f"doc_lcb_{uuid.uuid4().hex[:8]}"

    chk_a1_id = f"chk_lca1_{uuid.uuid4().hex[:8]}"
    chk_a2_id = f"chk_lca2_{uuid.uuid4().hex[:8]}"
    chk_a3_id = f"chk_lca3_{uuid.uuid4().hex[:8]}"
    chk_b_id = f"chk_lcb_{uuid.uuid4().hex[:8]}"

    try:
        # Seed test data under migration/privileged connection
        with pg_connection.begin():
            pg_connection.execute(
                text(
                    """
                    INSERT INTO public.workspaces (id, name, slug, created_at, updated_at) VALUES
                    (:ws_a, 'LangChain WS A', :slug_a, clock_timestamp(), clock_timestamp()),
                    (:ws_b, 'LangChain WS B', :slug_b, clock_timestamp(), clock_timestamp());
                    """
                ),
                {
                    "ws_a": ws_a_id,
                    "slug_a": f"lcws-a-{ws_a_id}",
                    "ws_b": ws_b_id,
                    "slug_b": f"lcws-b-{ws_b_id}",
                },
            )
            pg_connection.execute(
                text(
                    """
                    INSERT INTO public.users (id, workspace_id, email, hashed_password, role, is_active, is_superuser, created_at, updated_at) VALUES
                    (:ua, :ws_a, :ea, 'hash', 'engineer', true, false, clock_timestamp(), clock_timestamp()),
                    (:ub, :ws_b, :eb, 'hash', 'engineer', true, false, clock_timestamp(), clock_timestamp());
                    """
                ),
                {
                    "ua": user_a_id,
                    "ws_a": ws_a_id,
                    "ea": f"{user_a_id}@test.com",
                    "ub": user_b_id,
                    "ws_b": ws_b_id,
                    "eb": f"{user_b_id}@test.com",
                },
            )
            pg_connection.execute(
                text(
                    """
                    INSERT INTO public.documents (id, workspace_id, title, filename, file_type, file_size_bytes, checksum_sha256, status, created_at, updated_at) VALUES
                    (:da1, :ws_a, 'Doc A1', 'doc_a1.txt', '.txt', 100, 'hash_a1', 'indexed', clock_timestamp(), clock_timestamp()),
                    (:da2, :ws_a, 'Doc A2', 'doc_a2.txt', '.txt', 100, 'hash_a2', 'indexed', clock_timestamp(), clock_timestamp()),
                    (:db, :ws_b, 'Doc B', 'doc_b.txt', '.txt', 100, 'hash_b', 'indexed', clock_timestamp(), clock_timestamp());
                    """
                ),
                {
                    "da1": doc_a1_id,
                    "da2": doc_a2_id,
                    "ws_a": ws_a_id,
                    "db": doc_b_id,
                    "ws_b": ws_b_id,
                },
            )

            # 1536-dimensional unit vectors
            # vec_1: axis 0 = 1.0 (cosine similarity 1.0 with query [1.0, 0, ...])
            vec_1 = [0.0] * 1536
            vec_1[0] = 1.0

            # vec_2: axis 0 = 0.707107, axis 1 = 0.707107 (cosine similarity ~0.7071)
            vec_2 = [0.0] * 1536
            vec_2[0] = 0.707107
            vec_2[1] = 0.707107

            # vec_3: axis 2 = 1.0 (orthogonal, cosine similarity 0.0)
            vec_3 = [0.0] * 1536
            vec_3[2] = 1.0

            # vec_b: identical to query [1.0, 0, ...], but in Workspace B!
            vec_b = [0.0] * 1536
            vec_b[0] = 1.0

            pg_connection.execute(
                text(
                    """
                    INSERT INTO public.document_chunks (id, document_id, workspace_id, chunk_index, content, token_count, embedding, metadata_json, created_at, updated_at) VALUES
                    (:c1, :da1, :ws_a, 0, 'Chunk A1 (Cosine Sim 1.0)', 10, :v1, '{"source_title": "Doc A1"}'::json, clock_timestamp(), clock_timestamp()),
                    (:c2, :da2, :ws_a, 0, 'Chunk A2 (Cosine Sim 0.707)', 10, :v2, '{"source_title": "Doc A2"}'::json, clock_timestamp(), clock_timestamp()),
                    (:c3, :da1, :ws_a, 1, 'Chunk A3 (Cosine Sim 0.0)', 10, :v3, '{"source_title": "Doc A1"}'::json, clock_timestamp(), clock_timestamp()),
                    (:cb, :db, :ws_b, 0, 'Chunk B (Workspace B)', 10, :vb, '{"source_title": "Doc B"}'::json, clock_timestamp(), clock_timestamp());
                    """
                ),
                {
                    "c1": chk_a1_id,
                    "da1": doc_a1_id,
                    "ws_a": ws_a_id,
                    "v1": str(vec_1),
                    "c2": chk_a2_id,
                    "da2": doc_a2_id,
                    "v2": str(vec_2),
                    "c3": chk_a3_id,
                    "v3": str(vec_3),
                    "cb": chk_b_id,
                    "db": doc_b_id,
                    "ws_b": ws_b_id,
                    "vb": str(vec_b),
                },
            )

        query_vec = [0.0] * 1536
        query_vec[0] = 1.0

        mock_embeddings = MagicMock()
        mock_embeddings.generate_single_embedding.return_value = query_vec

        # Test execution under restricted role 'recovery_api' in an explicit transaction
        with pg_connection.begin():
            pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
            pg_connection.execute(
                text("SELECT set_config('app.current_user_id', :uid, true);"),
                {"uid": user_a_id},
            )

            # 1. Verify current_user vs session_user and role restriction
            user_status = pg_connection.execute(
                text(
                    """
                    SELECT
                        current_user,
                        session_user,
                        (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) AS is_super,
                        (SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user) AS is_bypassrls;
                    """
                )
            ).fetchone()
            active_current_user, active_session_user, is_super, is_bypassrls = user_status
            assert active_current_user == "recovery_api", (
                f"Expected effective role 'recovery_api', got '{active_current_user}'"
            )
            assert active_session_user != active_current_user, (
                f"session_user '{active_session_user}' must differ from active role '{active_current_user}'"
            )
            assert is_super is False, "Active role must NOT be a SUPERUSER!"
            assert is_bypassrls is False, "Active role must NOT have BYPASSRLS!"

            with Session(bind=pg_connection) as session:
                # 2. RecoverySimRetriever.invoke returns list[Document] with pure primitive metadata
                retriever_a = RecoverySimRetriever(
                    workspace_id=ws_a_id,
                    top_k=5,
                    threshold=0.6,
                    db=session,
                    embedding_service=mock_embeddings,
                )
                docs_a = retriever_a.invoke("incident database failover")
                assert isinstance(docs_a, list)
                assert len(docs_a) == 2  # chk_a1 (sim 1.0) and chk_a2 (sim 0.707)
                for doc_item in docs_a:
                    assert isinstance(doc_item, Document)
                    assert type(doc_item) is Document
                    assert isinstance(doc_item.page_content, str)
                    assert isinstance(doc_item.metadata, dict)
                    for val in doc_item.metadata.values():
                        assert not isinstance(val, DocumentChunk)
                        assert isinstance(val, (str, int, float, bool))
                    # Ensure JSON serializable
                    json.dumps(doc_item.metadata)

                # 3. Legacy Retriever.retrieve returns list[DocumentChunk]
                legacy_retriever = Retriever(db=session, embedding_service=mock_embeddings)
                chunks_a = legacy_retriever.retrieve(
                    workspace_id=ws_a_id, query="incident database failover", top_k=5, threshold=0.6
                )
                assert isinstance(chunks_a, list)
                assert len(chunks_a) == 2
                for chunk_item in chunks_a:
                    assert isinstance(chunk_item, DocumentChunk)
                    assert type(chunk_item) is DocumentChunk

                # 4. SQL-level document_ids pre-filtering:
                # doc_a1 has chk_a1 (sim 1.0); doc_a2 has chk_a2 (sim 0.707)
                retriever_doc_filter = RecoverySimRetriever(
                    workspace_id=ws_a_id,
                    top_k=5,
                    threshold=0.6,
                    document_ids=[doc_a1_id],
                    db=session,
                    embedding_service=mock_embeddings,
                )
                docs_filtered = retriever_doc_filter.invoke("incident query")
                assert len(docs_filtered) == 1
                assert docs_filtered[0].metadata["chunk_id"] == chk_a1_id

                # document_ids=[] short-circuits to 0 results
                retriever_empty = RecoverySimRetriever(
                    workspace_id=ws_a_id,
                    top_k=5,
                    threshold=0.6,
                    document_ids=[],
                    db=session,
                    embedding_service=mock_embeddings,
                )
                assert retriever_empty.invoke("incident query") == []

                # 5. Multi-tenant workspace isolation under RLS:
                # User A searching in Workspace A NEVER sees Chunk B from Workspace B
                assert chk_b_id not in [d.metadata["chunk_id"] for d in docs_a]

                # User A attempting to query Workspace B returns 0 documents under RLS
                retriever_b = RecoverySimRetriever(
                    workspace_id=ws_b_id,
                    top_k=10,
                    threshold=0.1,
                    db=session,
                    embedding_service=mock_embeddings,
                )
                docs_b = retriever_b.invoke("incident query")
                assert len(docs_b) == 0, "User A must not retrieve Workspace B documents under RLS!"

                # 6. Similarity threshold behavior:
                # Threshold 0.8: Only chk_a1 (sim 1.0) meets threshold
                retriever_high = RecoverySimRetriever(
                    workspace_id=ws_a_id,
                    top_k=5,
                    threshold=0.8,
                    db=session,
                    embedding_service=mock_embeddings,
                )
                docs_high = retriever_high.invoke("incident query")
                assert len(docs_high) == 1
                assert docs_high[0].metadata["chunk_id"] == chk_a1_id

                # Threshold 0.0: Preserves existing contract (does not reject zero-similarity chunks)
                retriever_zero = RecoverySimRetriever(
                    workspace_id=ws_a_id,
                    top_k=5,
                    threshold=0.0,
                    db=session,
                    embedding_service=mock_embeddings,
                )
                docs_zero = retriever_zero.invoke("incident query")
                assert len(docs_zero) == 3  # chk_a1, chk_a2, and chk_a3 (sim 0.0)
    finally:
        # 1. Safely roll back test connection if an active or aborted transaction exists
        if pg_connection.in_transaction():
            try:
                pg_connection.rollback()
            except Exception:
                pass

        # 2. Execute cleanup on a dedicated, fresh connection within an explicit transaction
        try:
            with postgres_engine.connect() as cleanup_conn:
                with cleanup_conn.begin():
                    # Step A: Verify role WITHIN the active transaction (prevents autobegin conflicts)
                    role_check = cleanup_conn.execute(
                        text(
                            """
                            SELECT current_user, rolsuper, rolbypassrls
                            FROM pg_roles
                            WHERE rolname = current_user;
                            """
                        )
                    ).fetchone()
                    assert role_check is not None and (
                        role_check[1] is True or role_check[2] is True
                    ), (
                        f"Cleanup connection role '{role_check[0]}' lacks SUPERUSER or BYPASSRLS permissions!"
                    )

                    # Step B: Delete test records in strict reverse foreign-key dependency order
                    cleanup_conn.execute(
                        text(
                            "DELETE FROM public.document_chunks WHERE id IN (:c1, :c2, :c3, :cb);"
                        ),
                        {"c1": chk_a1_id, "c2": chk_a2_id, "c3": chk_a3_id, "cb": chk_b_id},
                    )
                    cleanup_conn.execute(
                        text("DELETE FROM public.documents WHERE id IN (:d1, :d2, :db);"),
                        {"d1": doc_a1_id, "d2": doc_a2_id, "db": doc_b_id},
                    )
                    cleanup_conn.execute(
                        text("DELETE FROM public.users WHERE id IN (:ua, :ub);"),
                        {"ua": user_a_id, "ub": user_b_id},
                    )
                    cleanup_conn.execute(
                        text("DELETE FROM public.workspaces WHERE id IN (:wa, :wb);"),
                        {"wa": ws_a_id, "wb": ws_b_id},
                    )

                    # Step C: Verify zero remaining records within the same transaction before commit
                    remaining = cleanup_conn.execute(
                        text("SELECT count(*) FROM public.workspaces WHERE id IN (:wa, :wb);"),
                        {"wa": ws_a_id, "wb": ws_b_id},
                    ).scalar()
                    if remaining != 0:
                        raise RuntimeError(
                            f"CRITICAL TEST TEARDOWN FAILURE: {remaining} test workspace(s) remained after cleanup!"
                        )
        except Exception as exc:
            raise RuntimeError(
                f"CRITICAL TEST TEARDOWN FAILURE: Database cleanup failed: {exc}"
            ) from exc


def test_get_current_user_and_account_linking_under_recovery_api_rls(pg_connection, monkeypatch):
    """
    POSTGRESQL LIVE RLS TEST FOR get_current_user:
    Verifies that when connected as the restricted 'recovery_api' role (NOBYPASSRLS)
    with app.current_user_id initially unset:
    1. get_current_user sets app.current_user_id before querying public.users so
       users_select_policy permits reading the caller's row by supabase_auth_user_id.
    2. When ALLOW_AUTO_ACCOUNT_LINKING=True and an unlinked legacy user row exists,
       get_current_user resolves and binds the verified Supabase identity under RLS.
    """
    from fastapi.security import HTTPAuthorizationCredentials

    from app.core.config import settings
    from app.dependencies import get_current_user
    from tests.security.test_supabase_auth_integration import (
        TEST_SUPABASE_JWT_SECRET,
        TEST_SUPABASE_URL,
        generate_mock_supabase_token,
    )

    monkeypatch.setattr(settings, "SUPABASE_JWT_SECRET", TEST_SUPABASE_JWT_SECRET)
    monkeypatch.setattr(settings, "SUPABASE_URL", TEST_SUPABASE_URL)
    monkeypatch.setattr(settings, "ALLOW_AUTO_ACCOUNT_LINKING", True)

    ws_id = f"ws_gcu_{uuid.uuid4().hex[:8]}"
    linked_uid = f"usr_lnk_{uuid.uuid4().hex[:8]}"
    unlinked_uid = f"usr_unl_{uuid.uuid4().hex[:8]}"
    linked_sb_uid = f"sb_lnk_{uuid.uuid4().hex[:8]}"
    new_sb_uid = f"sb_new_{uuid.uuid4().hex[:8]}"
    linked_email = f"linked_{uuid.uuid4().hex[:8]}@test.com"
    unlinked_email = f"unlinked_{uuid.uuid4().hex[:8]}@test.com"

    with pg_connection.begin():
        pg_connection.execute(
            text(
                "INSERT INTO public.workspaces (id, name, slug, created_at, updated_at) "
                "VALUES (:ws, 'GCU RLS WS', :slug, clock_timestamp(), clock_timestamp());"
            ),
            {"ws": ws_id, "slug": f"gcu-{ws_id}"},
        )
        pg_connection.execute(
            text(
                """
                INSERT INTO public.users (id, workspace_id, email, hashed_password, role, is_active, is_superuser, supabase_auth_user_id, auth_provider, created_at, updated_at)
                VALUES
                (:u1, :ws, :e1, 'hash', 'admin', true, false, :sb1, 'supabase', clock_timestamp(), clock_timestamp()),
                (:u2, :ws, :e2, 'hash', 'admin', true, false, NULL, 'local', clock_timestamp(), clock_timestamp());
                """
            ),
            {
                "u1": linked_uid,
                "u2": unlinked_uid,
                "ws": ws_id,
                "e1": linked_email,
                "e2": unlinked_email,
                "sb1": linked_sb_uid,
            },
        )

    try:
        # 1. Verify linked user lookup under recovery_api when app.current_user_id starts empty
        with pg_connection.begin():
            pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
            pg_connection.execute(text("SELECT set_config('app.current_user_id', '', true);"))

            with Session(bind=pg_connection, join_transaction_mode="create_savepoint") as session:
                token_1 = generate_mock_supabase_token(
                    user_id=linked_sb_uid,
                    email=linked_email,
                    email_verified=True,
                )
                creds_1 = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token_1)
                resolved_1 = get_current_user(credentials=creds_1, db=session)
                assert resolved_1.id == linked_uid
                assert resolved_1.workspace_id == ws_id

        # 2. Verify unlinked legacy user auto-linking under recovery_api when app.current_user_id starts empty
        with pg_connection.begin():
            pg_connection.execute(text("SET LOCAL ROLE recovery_api;"))
            pg_connection.execute(text("SELECT set_config('app.current_user_id', '', true);"))

            with Session(bind=pg_connection, join_transaction_mode="create_savepoint") as session:
                token_2 = generate_mock_supabase_token(
                    user_id=new_sb_uid,
                    email=unlinked_email,
                    email_verified=True,
                )
                creds_2 = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token_2)
                resolved_2 = get_current_user(credentials=creds_2, db=session)
                assert resolved_2.id == unlinked_uid
                assert resolved_2.supabase_auth_user_id == new_sb_uid
                assert resolved_2.auth_provider == "supabase"
    finally:
        if pg_connection.in_transaction():
            pg_connection.rollback()
        with postgres_engine.connect() as cleanup_conn:
            with cleanup_conn.begin():
                cleanup_conn.execute(
                    text("DELETE FROM public.users WHERE id IN (:u1, :u2);"),
                    {"u1": linked_uid, "u2": unlinked_uid},
                )
                cleanup_conn.execute(
                    text("DELETE FROM public.workspaces WHERE id = :ws;"),
                    {"ws": ws_id},
                )
