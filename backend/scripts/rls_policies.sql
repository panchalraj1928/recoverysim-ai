-- =============================================================================
-- RecoverySim AI — Supabase PostgreSQL Row Level Security (RLS) Policies
-- =============================================================================
-- This script configures multi-tenant workspace isolation at the PostgreSQL layer.
--
-- SECURITY ARCHITECTURE:
-- 1. Untrusted client headers/parameters are NEVER used as authorization boundaries.
-- 2. Identity is established via cryptographically verified auth.uid() OR
--    the backend-verified local session variable 'app.current_user_id' strictly
--    when the connected session role (SESSION_USER) is the trusted application user ('recovery_api').
-- 3. The FastAPI backend does NOT use the superuser 'postgres' for routine application traffic;
--    it connects using the restricted, non-superuser role 'recovery_api' (NOSUPERUSER, NOBYPASSRLS).
-- 4. Workspace access is validated by checking membership in the 'users' table,
--    matching either the internal primary key (users.id) or the mapped Supabase identity (users.supabase_auth_user_id).
-- 5. Superusers (is_superuser = true) have platform-wide access.
-- 6. Audit logs are strictly immutable (append-only for authenticated users and application role).
-- 7. Privilege Escalation Prevention: Triggers and discrete RLS policies forbid ordinary workspace
--    members from altering user roles, is_superuser flags, workspace memberships, or identity mappings.
-- =============================================================================

-- 0. Provision the restricted, non-superuser application role 'recovery_api'
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'recovery_api') THEN
        CREATE ROLE recovery_api WITH LOGIN NOINHERIT;
    END IF;
END
$$;


-- 1. Helper function: Get current authenticated user ID
-- Uses SESSION_USER to identify the actual connected database session role,
-- preventing caller impersonation inside SECURITY DEFINER execution blocks.
CREATE OR REPLACE FUNCTION public.get_current_user_id() 
RETURNS text 
LANGUAGE plpgsql 
STABLE 
SET search_path = public, pg_temp
AS $$
DECLARE
    v_uid text;
BEGIN
    -- 1. In Supabase client / PostgREST requests: verify cryptographically via auth.uid()
    BEGIN
        v_uid := auth.uid()::text;
    EXCEPTION WHEN OTHERS THEN
        v_uid := NULL;
    END;

    IF v_uid IS NOT NULL THEN
        RETURN v_uid;
    END IF;

    -- 2. In trusted backend service requests (FastAPI connecting as recovery_api):
    -- Explicitly inspect SESSION_USER (the authenticating connection role).
    -- PostgREST client connections (SESSION_USER = 'authenticator') and direct anon/authenticated
    -- callers are STRICTLY FORBIDDEN from using session-setting fallback.
    IF SESSION_USER IN ('recovery_api', 'postgres', 'service_role') THEN
        RETURN NULLIF(current_setting('app.current_user_id', true), '');
    END IF;

    -- Untrusted role without valid auth.uid()
    RETURN NULL;
END;
$$;

REVOKE ALL ON FUNCTION public.get_current_user_id() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.get_current_user_id() TO authenticated, service_role, postgres, recovery_api;


-- 2. Helper function: Verify if user belongs to target workspace
-- SECURITY DEFINER allows querying public.users under definer privileges,
-- avoiding recursive RLS evaluation deadlocks while enforcing pinned search_path.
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

    -- Support both internal primary key (users.id) and Supabase Auth mapping (users.supabase_auth_user_id)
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


-- 3. Enable RLS on all tenant tables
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


-- 4. Create Policies for Each Table (Applies to PostgREST 'authenticated' and FastAPI 'recovery_api')

-- 4.1 Workspaces Policies
-- Uses column 'id' (workspaces primary key) as the tenant identifier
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

-- 4.2 Users Policies
-- Discrete policies preventing ordinary workspace members from modifying roles, identities, or memberships.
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

DROP POLICY IF EXISTS users_update_policy ON public.users
;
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

-- 4.2.1 Trigger to enforce immutability of roles, superuser status, and identities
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
    -- Superuser and service_role bypass trigger restrictions
    IF CURRENT_USER IN ('postgres', 'service_role') AND SESSION_USER IN ('postgres', 'service_role') THEN
        RETURN NEW;
    END IF;

    v_caller_id := public.get_current_user_id();
    IF v_caller_id IS NULL THEN
        RAISE EXCEPTION 'Unauthorized: Caller identity is missing.';
    END IF;

    -- Query caller's administrative status
    SELECT (u.role = 'admin' OR u.is_superuser = true), u.is_superuser
    INTO v_is_admin, v_is_superuser
    FROM public.users u
    WHERE (u.id = v_caller_id OR u.supabase_auth_user_id = v_caller_id)
      AND u.is_active = true;

    -- Rule 1: Non-superusers cannot alter is_superuser
    IF NEW.is_superuser IS DISTINCT FROM OLD.is_superuser AND NOT v_is_superuser THEN
        RAISE EXCEPTION 'Privilege escalation: Only superusers can modify is_superuser.';
    END IF;

    -- Rule 2: Ordinary members cannot alter user roles
    IF NEW.role IS DISTINCT FROM OLD.role AND NOT v_is_admin THEN
        RAISE EXCEPTION 'Privilege escalation: Only workspace admins can modify user roles.';
    END IF;

    -- Rule 3: Ordinary members cannot alter workspace membership
    IF NEW.workspace_id IS DISTINCT FROM OLD.workspace_id AND NOT v_is_superuser THEN
        RAISE EXCEPTION 'Forbidden: User workspace membership cannot be altered.';
    END IF;

    -- Rule 4: supabase_auth_user_id is immutable once established
    IF OLD.supabase_auth_user_id IS NOT NULL AND NEW.supabase_auth_user_id IS DISTINCT FROM OLD.supabase_auth_user_id THEN
        RAISE EXCEPTION 'Forbidden: supabase_auth_user_id mapping is immutable once established.';
    END IF;

    -- Rule 5: Cannot attach supabase_auth_user_id to another user record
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


-- 4.3 Projects Policy
DROP POLICY IF EXISTS projects_isolation_policy ON public.projects;
CREATE POLICY projects_isolation_policy ON public.projects
    FOR ALL
    TO authenticated, recovery_api
    USING (public.is_workspace_member(workspace_id))
    WITH CHECK (public.is_workspace_member(workspace_id));

-- 4.4 Services Policy
-- Direct workspace_id foreign key enables single-level index filtering without joins
DROP POLICY IF EXISTS services_isolation_policy ON public.services;
CREATE POLICY services_isolation_policy ON public.services
    FOR ALL
    TO authenticated, recovery_api
    USING (public.is_workspace_member(workspace_id))
    WITH CHECK (public.is_workspace_member(workspace_id));

-- 4.5 Documents Policy
DROP POLICY IF EXISTS documents_isolation_policy ON public.documents;
CREATE POLICY documents_isolation_policy ON public.documents
    FOR ALL
    TO authenticated, recovery_api
    USING (public.is_workspace_member(workspace_id))
    WITH CHECK (public.is_workspace_member(workspace_id));

-- 4.6 Document Chunks Policy
DROP POLICY IF EXISTS document_chunks_isolation_policy ON public.document_chunks;
CREATE POLICY document_chunks_isolation_policy ON public.document_chunks
    FOR ALL
    TO authenticated, recovery_api
    USING (public.is_workspace_member(workspace_id))
    WITH CHECK (public.is_workspace_member(workspace_id));

-- 4.7 Runbooks Policy
DROP POLICY IF EXISTS runbooks_isolation_policy ON public.runbooks;
CREATE POLICY runbooks_isolation_policy ON public.runbooks
    FOR ALL
    TO authenticated, recovery_api
    USING (public.is_workspace_member(workspace_id))
    WITH CHECK (public.is_workspace_member(workspace_id));

-- 4.8 Simulations Policy
DROP POLICY IF EXISTS simulations_isolation_policy ON public.simulations;
CREATE POLICY simulations_isolation_policy ON public.simulations
    FOR ALL
    TO authenticated, recovery_api
    USING (public.is_workspace_member(workspace_id))
    WITH CHECK (public.is_workspace_member(workspace_id));

-- 4.9 Incidents Policy
DROP POLICY IF EXISTS incidents_isolation_policy ON public.incidents;
CREATE POLICY incidents_isolation_policy ON public.incidents
    FOR ALL
    TO authenticated, recovery_api
    USING (public.is_workspace_member(workspace_id))
    WITH CHECK (public.is_workspace_member(workspace_id));

-- 4.10 Evaluations Policy
DROP POLICY IF EXISTS evaluations_isolation_policy ON public.evaluations;
CREATE POLICY evaluations_isolation_policy ON public.evaluations
    FOR ALL
    TO authenticated, recovery_api
    USING (public.is_workspace_member(workspace_id))
    WITH CHECK (public.is_workspace_member(workspace_id));

-- 4.11 Audit Logs Policies (Strictly Immutable Audit Trail)
-- Authenticated users and recovery_api can SELECT and INSERT audit events for their workspace.
-- No UPDATE or DELETE policies are granted, making audit records append-only.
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

-- Note: The service_role and postgres superuser bypass RLS by default in Supabase,
-- allowing asynchronous Celery workers and administrative operations full access.

-- 5. Schema & Table Grants for Supabase & Application Roles
GRANT USAGE ON SCHEMA public TO authenticated, service_role, recovery_api;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO authenticated, recovery_api;
GRANT ALL ON ALL TABLES IN SCHEMA public TO service_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO authenticated, service_role, recovery_api;
GRANT ALL ON ALL ROUTINES IN SCHEMA public TO service_role, recovery_api;

-- Default privileges for future tables created in public schema
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO recovery_api;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO recovery_api;


-- =============================================================================
-- 6. Atomic Workspace & User Bootstrap Function
-- Resolves the RLS chicken-and-egg bootstrap deadlock under recovery_api.
-- =============================================================================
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

    -- 1. Acquire transaction-scoped advisory lock derived from Supabase UID
    v_lock_key := ('x' || substr(md5('rs_bootstrap:' || p_supabase_auth_user_id), 1, 16))::bit(64)::bigint;
    PERFORM pg_advisory_xact_lock(v_lock_key);

    -- 2. Idempotency Check: User already onboarded with this Supabase identity
    SELECT * INTO v_existing_user FROM public.users u WHERE u.supabase_auth_user_id = p_supabase_auth_user_id;
    IF FOUND THEN
        SELECT * INTO v_ws FROM public.workspaces w WHERE w.id = v_existing_user.workspace_id;
        RETURN QUERY SELECT v_ws.id::text, v_existing_user.id::text, v_ws.name::text, v_ws.slug::text, v_existing_user.role::text, v_existing_user.email::text, true;
        RETURN;
    END IF;

    -- 3. Collision Check: Email already belongs to an existing user
    SELECT * INTO v_existing_user FROM public.users u WHERE u.email = lower(trim(p_email));
    IF FOUND THEN
        IF v_existing_user.supabase_auth_user_id IS NOT NULL AND v_existing_user.supabase_auth_user_id <> p_supabase_auth_user_id THEN
            RAISE EXCEPTION 'ERR_IDENTITY_CONFLICT: Email % is already bound to another identity.', p_email;
        ELSIF v_existing_user.supabase_auth_user_id IS NULL THEN
            RAISE EXCEPTION 'ERR_LEGACY_ACCOUNT_EXISTS: An account with email % already exists. Please log in directly to link your account.', p_email;
        END IF;
    END IF;

    -- 4. Atomically insert Workspace and User
    v_ws_id := 'ws_' || substr(md5(random()::text || clock_timestamp()::text), 1, 16);
    v_slug := lower(trim(p_workspace_slug));

    BEGIN
        INSERT INTO public.workspaces (id, name, slug, is_active, created_at, updated_at)
        VALUES (v_ws_id, trim(p_workspace_name), v_slug, true, clock_timestamp(), clock_timestamp())
        RETURNING * INTO v_ws;
    EXCEPTION WHEN unique_violation THEN
        -- Handle concurrent slug clash by appending a 4-character random suffix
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

-- 7. Strictly revoke PostgREST RPC execute privileges
REVOKE ALL ON FUNCTION public.bootstrap_initial_workspace(text, text, text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.bootstrap_initial_workspace(text, text, text, text, text) FROM anon, authenticated;
GRANT EXECUTE ON FUNCTION public.bootstrap_initial_workspace(text, text, text, text, text) TO recovery_api, service_role, postgres;

