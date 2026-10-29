"""add_rls_policies_and_triggers

Revision ID: c4a1e8f29d10
Revises: 3b98c1f0d23a
Create Date: 2026-10-28 06:15:00.000000

"""

import os
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4a1e8f29d10"
down_revision: str | None = "3b98c1f0d23a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    # 1. Provision restricted, non-superuser application role 'recovery_api'
    # Also ensure standard Supabase/PostgREST roles exist if running in standalone Postgres
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'recovery_api') THEN
                CREATE ROLE recovery_api WITH LOGIN NOINHERIT;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                CREATE ROLE authenticated NOLOGIN NOINHERIT;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                CREATE ROLE anon NOLOGIN NOINHERIT;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
                CREATE ROLE service_role NOLOGIN NOINHERIT;
            END IF;
        END
        $$;
        """
    )

    # 2. Helper functions with pinned search_path
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.get_current_user_id()
        RETURNS text
        LANGUAGE plpgsql
        STABLE
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_uid text;
        BEGIN
            BEGIN
                v_uid := auth.uid()::text;
            EXCEPTION WHEN OTHERS THEN
                v_uid := NULL;
            END;

            IF v_uid IS NOT NULL THEN
                RETURN v_uid;
            END IF;

            IF SESSION_USER IN ('recovery_api', 'postgres', 'service_role') THEN
                RETURN NULLIF(current_setting('app.current_user_id', true), '');
            END IF;

            RETURN NULL;
        END;
        $$;

        REVOKE ALL ON FUNCTION public.get_current_user_id() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.get_current_user_id() TO authenticated, service_role, postgres, recovery_api;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.is_workspace_member(target_ws_id text)
        RETURNS boolean
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_user_id text;
        BEGIN
            v_user_id := public.get_current_user_id();
            IF v_user_id IS NULL OR target_ws_id IS NULL THEN
                RETURN false;
            END IF;

            RETURN EXISTS (
                SELECT 1 FROM public.users
                WHERE (users.id = v_user_id OR users.supabase_auth_user_id = v_user_id)
                  AND (users.workspace_id = target_ws_id OR users.is_superuser = true)
                  AND users.is_active = true
            );
        END;
        $$;

        REVOKE ALL ON FUNCTION public.is_workspace_member(text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION public.is_workspace_member(text) TO authenticated, service_role, postgres, recovery_api;

        CREATE OR REPLACE FUNCTION public.resolve_user_id_by_verified_email(p_email text)
        RETURNS text
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_uid text;
        BEGIN
            IF p_email IS NULL OR position('@' in p_email) = 0 THEN
                RETURN NULL;
            END IF;

            SELECT u.id INTO v_uid
            FROM public.users u
            WHERE lower(u.email) = lower(trim(p_email))
              AND u.is_active = true
            LIMIT 1;

            RETURN v_uid;
        END;
        $$;

        REVOKE ALL ON FUNCTION public.resolve_user_id_by_verified_email(text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION public.resolve_user_id_by_verified_email(text) FROM anon, authenticated;
        GRANT EXECUTE ON FUNCTION public.resolve_user_id_by_verified_email(text) TO recovery_api, service_role, postgres;
        """
    )

    # 3. Enable RLS on all 11 tenant tables
    op.execute(
        """
        ALTER TABLE public.workspaces ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.projects ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.services ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.document_chunks ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.runbooks ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.simulations ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.incidents ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.evaluations ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
        """
    )

    # 4. Table Policies
    # 4.1 Workspaces Policies
    op.execute(
        """
        DROP POLICY IF EXISTS workspaces_isolation_policy ON public.workspaces;
        DROP POLICY IF EXISTS workspaces_select_policy ON public.workspaces;
        CREATE POLICY workspaces_select_policy ON public.workspaces
            FOR SELECT
            TO authenticated, recovery_api
            USING (public.is_workspace_member(id));

        DROP POLICY IF EXISTS workspaces_update_policy ON public.workspaces;
        CREATE POLICY workspaces_update_policy ON public.workspaces
            FOR UPDATE
            TO authenticated, recovery_api
            USING (public.is_workspace_member(id))
            WITH CHECK (public.is_workspace_member(id));

        DROP POLICY IF EXISTS workspaces_insert_policy ON public.workspaces;
        CREATE POLICY workspaces_insert_policy ON public.workspaces
            FOR INSERT
            TO authenticated, recovery_api
            WITH CHECK (
                EXISTS (
                    SELECT 1 FROM public.users
                    WHERE (users.id = public.get_current_user_id() OR users.supabase_auth_user_id = public.get_current_user_id())
                      AND (users.role = 'admin' OR users.is_superuser = true)
                      AND users.is_active = true
                )
            );

        DROP POLICY IF EXISTS workspaces_delete_policy ON public.workspaces;
        CREATE POLICY workspaces_delete_policy ON public.workspaces
            FOR DELETE
            TO authenticated, recovery_api
            USING (
                EXISTS (
                    SELECT 1 FROM public.users
                    WHERE (users.id = public.get_current_user_id() OR users.supabase_auth_user_id = public.get_current_user_id())
                      AND users.is_superuser = true
                      AND users.is_active = true
                )
            );
        """
    )

    # 4.2 Users Policies
    op.execute(
        """
        DROP POLICY IF EXISTS users_isolation_policy ON public.users;
        DROP POLICY IF EXISTS users_select_policy ON public.users;
        CREATE POLICY users_select_policy ON public.users
            FOR SELECT
            TO authenticated, recovery_api
            USING (
                id = public.get_current_user_id()
                OR supabase_auth_user_id = public.get_current_user_id()
                OR public.is_workspace_member(workspace_id)
            );

        DROP POLICY IF EXISTS users_insert_policy ON public.users;
        CREATE POLICY users_insert_policy ON public.users
            FOR INSERT
            TO authenticated, recovery_api
            WITH CHECK (
                EXISTS (
                    SELECT 1 FROM public.users u
                    WHERE (u.id = public.get_current_user_id() OR u.supabase_auth_user_id = public.get_current_user_id())
                      AND (u.role = 'admin' OR u.is_superuser = true)
                      AND u.workspace_id = users.workspace_id
                      AND u.is_active = true
                )
            );

        DROP POLICY IF EXISTS users_update_policy ON public.users;
        CREATE POLICY users_update_policy ON public.users
            FOR UPDATE
            TO authenticated, recovery_api
            USING (
                (id = public.get_current_user_id() OR supabase_auth_user_id = public.get_current_user_id())
                OR EXISTS (
                    SELECT 1 FROM public.users u
                    WHERE (u.id = public.get_current_user_id() OR u.supabase_auth_user_id = public.get_current_user_id())
                      AND (u.role = 'admin' OR u.is_superuser = true)
                      AND u.workspace_id = users.workspace_id
                      AND u.is_active = true
                )
            )
            WITH CHECK (
                public.is_workspace_member(workspace_id)
            );

        DROP POLICY IF EXISTS users_delete_policy ON public.users;
        CREATE POLICY users_delete_policy ON public.users
            FOR DELETE
            TO authenticated, recovery_api
            USING (
                EXISTS (
                    SELECT 1 FROM public.users u
                    WHERE (u.id = public.get_current_user_id() OR u.supabase_auth_user_id = public.get_current_user_id())
                      AND (u.role = 'admin' OR u.is_superuser = true)
                      AND u.workspace_id = users.workspace_id
                      AND u.is_active = true
                )
            );
        """
    )

    # 4.2.1 Trigger function and trigger for user immutability and role protection
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.enforce_user_immutability_and_roles()
        RETURNS trigger
        LANGUAGE plpgsql
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_caller_id text;
            v_is_admin boolean := false;
            v_is_superuser boolean := false;
        BEGIN
            IF CURRENT_USER IN ('postgres', 'service_role') AND SESSION_USER IN ('postgres', 'service_role') THEN
                RETURN NEW;
            END IF;

            v_caller_id := public.get_current_user_id();
            IF v_caller_id IS NULL THEN
                RAISE EXCEPTION 'Unauthorized: Caller identity is missing.';
            END IF;

            SELECT (u.role = 'admin' OR u.is_superuser = true), u.is_superuser
            INTO v_is_admin, v_is_superuser
            FROM public.users u
            WHERE (u.id = v_caller_id OR u.supabase_auth_user_id = v_caller_id)
              AND u.is_active = true;

            IF NEW.is_superuser IS DISTINCT FROM OLD.is_superuser AND NOT v_is_superuser THEN
                RAISE EXCEPTION 'Privilege escalation: Only superusers can modify is_superuser.';
            END IF;

            IF NEW.role IS DISTINCT FROM OLD.role AND NOT v_is_admin THEN
                RAISE EXCEPTION 'Privilege escalation: Only workspace admins can modify user roles.';
            END IF;

            IF NEW.workspace_id IS DISTINCT FROM OLD.workspace_id AND NOT v_is_superuser THEN
                RAISE EXCEPTION 'Forbidden: User workspace membership cannot be altered.';
            END IF;

            IF OLD.supabase_auth_user_id IS NOT NULL AND NEW.supabase_auth_user_id IS DISTINCT FROM OLD.supabase_auth_user_id THEN
                RAISE EXCEPTION 'Forbidden: supabase_auth_user_id mapping is immutable once established.';
            END IF;

            IF OLD.supabase_auth_user_id IS NULL AND NEW.supabase_auth_user_id IS NOT NULL THEN
                IF v_caller_id != NEW.id AND NOT v_is_superuser THEN
                    RAISE EXCEPTION 'Forbidden: Cannot attach Supabase identity to another user record.';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;

        DROP TRIGGER IF EXISTS trg_enforce_user_immutability ON public.users;
        CREATE TRIGGER trg_enforce_user_immutability
            BEFORE UPDATE ON public.users
            FOR EACH ROW
            EXECUTE FUNCTION public.enforce_user_immutability_and_roles();
        """
    )

    # 4.3 - 4.10 Standard Workspace Isolation Policies
    op.execute(
        """
        DROP POLICY IF EXISTS projects_isolation_policy ON public.projects;
        CREATE POLICY projects_isolation_policy ON public.projects
            FOR ALL
            TO authenticated, recovery_api
            USING (public.is_workspace_member(workspace_id))
            WITH CHECK (public.is_workspace_member(workspace_id));

        DROP POLICY IF EXISTS services_isolation_policy ON public.services;
        CREATE POLICY services_isolation_policy ON public.services
            FOR ALL
            TO authenticated, recovery_api
            USING (public.is_workspace_member(workspace_id))
            WITH CHECK (public.is_workspace_member(workspace_id));

        DROP POLICY IF EXISTS documents_isolation_policy ON public.documents;
        CREATE POLICY documents_isolation_policy ON public.documents
            FOR ALL
            TO authenticated, recovery_api
            USING (public.is_workspace_member(workspace_id))
            WITH CHECK (public.is_workspace_member(workspace_id));

        DROP POLICY IF EXISTS document_chunks_isolation_policy ON public.document_chunks;
        CREATE POLICY document_chunks_isolation_policy ON public.document_chunks
            FOR ALL
            TO authenticated, recovery_api
            USING (public.is_workspace_member(workspace_id))
            WITH CHECK (public.is_workspace_member(workspace_id));

        DROP POLICY IF EXISTS runbooks_isolation_policy ON public.runbooks;
        CREATE POLICY runbooks_isolation_policy ON public.runbooks
            FOR ALL
            TO authenticated, recovery_api
            USING (public.is_workspace_member(workspace_id))
            WITH CHECK (public.is_workspace_member(workspace_id));

        DROP POLICY IF EXISTS simulations_isolation_policy ON public.simulations;
        CREATE POLICY simulations_isolation_policy ON public.simulations
            FOR ALL
            TO authenticated, recovery_api
            USING (public.is_workspace_member(workspace_id))
            WITH CHECK (public.is_workspace_member(workspace_id));

        DROP POLICY IF EXISTS incidents_isolation_policy ON public.incidents;
        CREATE POLICY incidents_isolation_policy ON public.incidents
            FOR ALL
            TO authenticated, recovery_api
            USING (public.is_workspace_member(workspace_id))
            WITH CHECK (public.is_workspace_member(workspace_id));

        DROP POLICY IF EXISTS evaluations_isolation_policy ON public.evaluations;
        CREATE POLICY evaluations_isolation_policy ON public.evaluations
            FOR ALL
            TO authenticated, recovery_api
            USING (public.is_workspace_member(workspace_id))
            WITH CHECK (public.is_workspace_member(workspace_id));
        """
    )

    # 4.11 Audit Logs Policies (Append-only immutability)
    op.execute(
        """
        DROP POLICY IF EXISTS audit_logs_isolation_policy ON public.audit_logs;
        DROP POLICY IF EXISTS audit_logs_select_policy ON public.audit_logs;
        CREATE POLICY audit_logs_select_policy ON public.audit_logs
            FOR SELECT
            TO authenticated, recovery_api
            USING (public.is_workspace_member(workspace_id));

        DROP POLICY IF EXISTS audit_logs_insert_policy ON public.audit_logs;
        CREATE POLICY audit_logs_insert_policy ON public.audit_logs
            FOR INSERT
            TO authenticated, recovery_api
            WITH CHECK (public.is_workspace_member(workspace_id));
        """
    )

    # 5. Schema & Table Grants
    op.execute(
        """
        GRANT USAGE ON SCHEMA public TO authenticated, service_role, recovery_api;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO authenticated, recovery_api;
        GRANT ALL ON ALL TABLES IN SCHEMA public TO service_role;
        GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO authenticated, service_role, recovery_api;
        GRANT ALL ON ALL ROUTINES IN SCHEMA public TO service_role, recovery_api;

        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO recovery_api;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO recovery_api;
        """
    )

    # 6. Atomic Workspace & User Bootstrap Function
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.bootstrap_initial_workspace(
            p_supabase_auth_user_id text,
            p_email text,
            p_workspace_name text,
            p_workspace_slug text,
            p_full_name text DEFAULT NULL
        )
        RETURNS TABLE (
            workspace_id text,
            user_id text,
            workspace_name text,
            workspace_slug text,
            role text,
            email text,
            already_onboarded boolean
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE
            v_lock_key bigint;
            v_existing_user public.users%ROWTYPE;
            v_ws public.workspaces%ROWTYPE;
            v_ws_id text;
            v_user_id text;
            v_slug text;
        BEGIN
            IF p_supabase_auth_user_id IS NULL OR length(trim(p_supabase_auth_user_id)) = 0 THEN
                RAISE EXCEPTION 'ERR_INVALID_IDENTITY: Missing Supabase user identifier.';
            END IF;
            IF p_email IS NULL OR position('@' in p_email) = 0 THEN
                RAISE EXCEPTION 'ERR_INVALID_EMAIL: Valid email address is required.';
            END IF;

            v_lock_key := ('x' || substr(md5('rs_bootstrap:' || p_supabase_auth_user_id), 1, 16))::bit(64)::bigint;
            PERFORM pg_advisory_xact_lock(v_lock_key);

            SELECT * INTO v_existing_user FROM public.users u WHERE u.supabase_auth_user_id = p_supabase_auth_user_id;
            IF FOUND THEN
                SELECT * INTO v_ws FROM public.workspaces w WHERE w.id = v_existing_user.workspace_id;
                RETURN QUERY SELECT v_ws.id::text, v_existing_user.id::text, v_ws.name::text, v_ws.slug::text, v_existing_user.role::text, v_existing_user.email::text, true;
                RETURN;
            END IF;

            SELECT * INTO v_existing_user FROM public.users u WHERE u.email = lower(trim(p_email));
            IF FOUND THEN
                IF v_existing_user.supabase_auth_user_id IS NOT NULL AND v_existing_user.supabase_auth_user_id <> p_supabase_auth_user_id THEN
                    RAISE EXCEPTION 'ERR_IDENTITY_CONFLICT: Email % is already bound to another identity.', p_email;
                ELSIF v_existing_user.supabase_auth_user_id IS NULL THEN
                    RAISE EXCEPTION 'ERR_LEGACY_ACCOUNT_EXISTS: An account with email % already exists. Please log in directly to link your account.', p_email;
                END IF;
            END IF;

            v_ws_id := 'ws_' || substr(md5(random()::text || clock_timestamp()::text), 1, 16);
            v_slug := lower(trim(p_workspace_slug));

            BEGIN
                INSERT INTO public.workspaces (id, name, slug, is_active, created_at, updated_at)
                VALUES (v_ws_id, trim(p_workspace_name), v_slug, true, clock_timestamp(), clock_timestamp())
                RETURNING * INTO v_ws;
            EXCEPTION WHEN unique_violation THEN
                v_slug := substr(v_slug, 1, 120) || '-' || substr(md5(random()::text), 1, 4);
                INSERT INTO public.workspaces (id, name, slug, is_active, created_at, updated_at)
                VALUES (v_ws_id, trim(p_workspace_name), v_slug, true, clock_timestamp(), clock_timestamp())
                RETURNING * INTO v_ws;
            END;

            v_user_id := 'usr_' || substr(md5(random()::text || clock_timestamp()::text), 1, 16);
            INSERT INTO public.users (id, workspace_id, email, full_name, role, is_active, is_superuser, supabase_auth_user_id, auth_provider, created_at, updated_at)
            VALUES (v_user_id, v_ws.id, lower(trim(p_email)), trim(p_full_name), 'admin', true, false, p_supabase_auth_user_id, 'supabase', clock_timestamp(), clock_timestamp())
            RETURNING * INTO v_existing_user;

            RETURN QUERY SELECT v_ws.id::text, v_existing_user.id::text, v_ws.name::text, v_ws.slug::text, v_existing_user.role::text, v_existing_user.email::text, false;
        END;
        $$;

        REVOKE ALL ON FUNCTION public.bootstrap_initial_workspace(text, text, text, text, text) FROM PUBLIC;
        REVOKE ALL ON FUNCTION public.bootstrap_initial_workspace(text, text, text, text, text) FROM anon, authenticated;
        GRANT EXECUTE ON FUNCTION public.bootstrap_initial_workspace(text, text, text, text, text) TO recovery_api, service_role, postgres;
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    allow_downgrade = os.getenv("ALLOW_INSECURE_RLS_DOWNGRADE", "").strip().lower()
    if allow_downgrade not in ("true", "1", "yes"):
        raise RuntimeError(
            "CRITICAL SECURITY GUARD: Refusing to execute downgrade of migration c4a1e8f29d10. "
            "Downgrading this migration removes Row Level Security (RLS) policies and security triggers, "
            "which would expose database-level multi-tenant isolation and permit cross-tenant data access. "
            "If you intentionally wish to strip all database RLS protections, you must explicitly set "
            "the environment variable ALLOW_INSECURE_RLS_DOWNGRADE=true before invoking alembic downgrade."
        )

    # If explicitly authorized by operator:
    # 1. Drop trigger
    op.execute("DROP TRIGGER IF EXISTS trg_enforce_user_immutability ON public.users;")

    # 2. Drop functions
    op.execute(
        "DROP FUNCTION IF EXISTS public.bootstrap_initial_workspace(text, text, text, text, text);"
    )
    op.execute("DROP FUNCTION IF EXISTS public.resolve_user_id_by_verified_email(text);")
    op.execute("DROP FUNCTION IF EXISTS public.enforce_user_immutability_and_roles();")
    op.execute("DROP FUNCTION IF EXISTS public.is_workspace_member(text);")
    op.execute("DROP FUNCTION IF EXISTS public.get_current_user_id();")

    # 3. Drop all policies
    policies = [
        ("workspaces", "workspaces_select_policy"),
        ("workspaces", "workspaces_update_policy"),
        ("workspaces", "workspaces_insert_policy"),
        ("workspaces", "workspaces_delete_policy"),
        ("users", "users_select_policy"),
        ("users", "users_insert_policy"),
        ("users", "users_update_policy"),
        ("users", "users_delete_policy"),
        ("projects", "projects_isolation_policy"),
        ("services", "services_isolation_policy"),
        ("documents", "documents_isolation_policy"),
        ("document_chunks", "document_chunks_isolation_policy"),
        ("runbooks", "runbooks_isolation_policy"),
        ("simulations", "simulations_isolation_policy"),
        ("incidents", "incidents_isolation_policy"),
        ("evaluations", "evaluations_isolation_policy"),
        ("audit_logs", "audit_logs_select_policy"),
        ("audit_logs", "audit_logs_insert_policy"),
    ]
    for table, pol in policies:
        op.execute(f"DROP POLICY IF EXISTS {pol} ON public.{table};")

    # 4. Disable RLS
    tables = [
        "workspaces",
        "users",
        "projects",
        "services",
        "documents",
        "document_chunks",
        "runbooks",
        "simulations",
        "incidents",
        "evaluations",
        "audit_logs",
    ]
    for table in tables:
        op.execute(f"ALTER TABLE public.{table} DISABLE ROW LEVEL SECURITY;")
