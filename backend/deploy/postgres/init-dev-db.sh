#!/usr/bin/env bash
set -e

# ==============================================================================
# RecoverySim AI — Local Development PostgreSQL Initialization Script
# ==============================================================================
# Executed automatically by the official PostgreSQL/pgvector container during
# initial volume initialization via /docker-entrypoint-initdb.d/
#
# PURPOSE:
# 1. Enables the pgvector extension in the development database.
# 2. Provisions the restricted application runtime role 'recovery_api'
#    using the environment variable RECOVERY_API_DB_PASSWORD (with dev fallback).
# 3. Enforces least-privilege constraints: NOSUPERUSER, NOBYPASSRLS, NOCREATEDB,
#    NOCREATEROLE, and NOINHERIT.
# 4. Provisions standard PostgREST roles (authenticated, anon, service_role).
# 5. Grants database connection and schema usage to 'recovery_api'.
# ==============================================================================

DB_NAME="${POSTGRES_DB:-recoverysim}"
ADMIN_USER="${POSTGRES_USER:-postgres}"
RUNTIME_PASS="${RECOVERY_API_DB_PASSWORD:-recovery_api_password}"

echo ">>> [init-dev-db] Initializing database '${DB_NAME}' with admin user '${ADMIN_USER}'..."

psql -v ON_ERROR_STOP=1 --username "${ADMIN_USER}" --dbname "${DB_NAME}" <<-EOSQL
    -- 1. Enable pgvector extension
    CREATE EXTENSION IF NOT EXISTS vector;

    -- 2. Provision restricted application runtime role 'recovery_api'
    DO \$\$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'recovery_api') THEN
            CREATE ROLE recovery_api WITH LOGIN NOINHERIT PASSWORD '${RUNTIME_PASS}';
        ELSE
            ALTER ROLE recovery_api WITH LOGIN NOINHERIT PASSWORD '${RUNTIME_PASS}';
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
    \$\$;

    -- 3. Enforce strict least privilege on recovery_api
    ALTER ROLE recovery_api NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

    -- 4. Grant connection and baseline schema usage to recovery_api
    GRANT CONNECT ON DATABASE "${DB_NAME}" TO recovery_api;
    GRANT USAGE ON SCHEMA public TO recovery_api;
EOSQL

echo ">>> [init-dev-db] Initialization complete: 'recovery_api' provisioned with least privilege."
