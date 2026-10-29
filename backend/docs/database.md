# RecoverySim AI — Database Architecture & Setup Guide

RecoverySim AI uses **PostgreSQL 16 + pgvector** as its primary relational and vector storage engine, with **Supabase PostgreSQL** in production/staging and a containerized PostgreSQL + pgvector service for local development.

---

## 1. Security Architecture & Dual-Role Model

To maintain strict multi-tenant workspace isolation at the database layer, RecoverySim AI enforces a **Dual-Role Separation of Privilege**:

| Database Role | Privileges | Connection Parameter | Usage Boundary |
| :--- | :--- | :--- | :--- |
| **`recovery_api`** | `NOSUPERUSER`, `NOBYPASSRLS`, `NOCREATEDB`, `NOCREATEROLE`, `NOINHERIT` | `DATABASE_URL` | **Application Runtime Traffic Only.** FastAPI connects using this restricted role. Bound by Row Level Security (RLS) policies and triggers. |
| **`postgres`** (or Supabase Admin) | Superuser / DDL Owner | `MIGRATION_DATABASE_URL` | **Schema Migrations Only.** Used exclusively by operators during `alembic upgrade`. Never used for routine application queries. |

> [!WARNING]
> Routine application traffic must **never** connect as the `postgres` superuser. In PostgreSQL, superusers possess `BYPASSRLS`, which completely disables database-level tenant isolation and allows cross-tenant data leakage.

---

## 2. Local Development Setup (Fresh Machine)

For reproducible local development, `compose.dev.yaml` provides containerized **PostgreSQL 16 + pgvector** and **Redis**.

### Prerequisites
- Docker & Docker Compose
- Python 3.12+ (in `backend/.venv`)

### Step 1: Start Background Services
Run the local startup script or invoke Docker Compose:
```bash
./scripts/dev-up.sh
```
Or directly via Docker Compose:
```bash
docker compose -f compose.dev.yaml up -d db redis
```

This starts:
- `db`: `pgvector/pgvector:pg16` on port `5432` with health checks (`pg_isready`).
- Persistent storage: `postgres-dev-data` Docker volume.
- Automatic initialization: mounts `backend/deploy/postgres/init-dev-db.sh` into `/docker-entrypoint-initdb.d/`, which:
  1. Enables the `vector` extension.
  2. Provisions the restricted `recovery_api` role with `RECOVERY_API_DB_PASSWORD` (default: `recovery_api_password`).
  3. Enforces `NOSUPERUSER` and `NOBYPASSRLS`.
  4. Provisions baseline PostgREST roles (`authenticated`, `anon`, `service_role`).

### Step 2: Apply Database Migrations
Privileged migrations are **never** executed automatically on application startup. Run them using administrative credentials:
```bash
cd backend
MIGRATION_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/recoverysim .venv/bin/alembic upgrade head
```

### Step 3: Verify Schema & Security Pre-Flight
Run the strict read-only pre-flight audit tool:
```bash
python scripts/preflight_schema_audit.py --url postgresql+psycopg://postgres:postgres@localhost:5432/recoverysim
```

### Step 4: Run the FastAPI Application
The application connects using the restricted runtime credentials:
```bash
cd backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
Or run the full dev container stack:
```bash
docker compose -f compose.dev.yaml up backend
```
The backend automatically executes `scripts/wait_for_dependencies.py` to ensure database readiness before starting Uvicorn.

---

## 3. Configuring an Existing or Self-Hosted PostgreSQL Instance

If you are using an existing PostgreSQL 16 server (or a cloud provider other than Supabase), follow these steps to securely provision the required roles without exposing credentials:

### Step 1: Superuser Role Provisioning
Connect to your PostgreSQL database as superuser (`postgres`) and execute:
```sql
-- 1. Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;

-- 2. Provision restricted application runtime role
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'recovery_api') THEN
        CREATE ROLE recovery_api WITH LOGIN NOINHERIT PASSWORD 'YOUR_SECURE_RUNTIME_PASSWORD';
    ELSE
        ALTER ROLE recovery_api WITH LOGIN NOINHERIT PASSWORD 'YOUR_SECURE_RUNTIME_PASSWORD';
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

-- 3. Enforce least privilege on recovery_api
ALTER ROLE recovery_api NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;

-- 4. Grant connection and baseline schema usage
GRANT CONNECT ON DATABASE your_database_name TO recovery_api;
GRANT USAGE ON SCHEMA public TO recovery_api;
```

### Step 2: Configure Environment Variables
Set the application runtime connection string in `backend/.env`:
```ini
RECOVERY_API_DB_PASSWORD=YOUR_SECURE_RUNTIME_PASSWORD
DATABASE_URL=postgresql+psycopg://recovery_api:YOUR_SECURE_RUNTIME_PASSWORD@your-db-host:5432/your_database_name
```

### Step 3: Run Alembic Migrations
Run Alembic supplying administrative credentials strictly for the duration of the migration:
```bash
cd backend
MIGRATION_DATABASE_URL=postgresql+psycopg://postgres:YOUR_POSTGRES_ADMIN_PASSWORD@your-db-host:5432/your_database_name alembic upgrade head
```

---

## 4. Production Supabase Setup

In production, Supabase provides two connection pooler modes:

### 1. Application Runtime Connection (Transaction Pooler / Port 6543)
Configure the FastAPI application runtime to connect through the Supavisor Transaction Pooler on port `6543` using the `recovery_api` role:
```ini
DATABASE_URL=postgresql+psycopg://recovery_api:YOUR_RECOVERY_API_PASSWORD@aws-0-region.pooler.supabase.com:6543/postgres
```

### 2. Migration DDL Connection (Session Mode / Port 5432)
Schema migrations require administrative DDL locks and must connect directly to port `5432`:
```ini
MIGRATION_DATABASE_URL=postgresql+psycopg://postgres:YOUR_POSTGRES_PASSWORD@db.YOUR_PROJECT_REF.supabase.co:5432/postgres
```

---

## 5. Schema Entities

- **`workspaces`**: Multi-tenant isolation boundary (`id`, `name`, `slug`, `is_active`).
- **`users`**: Platform accounts (`id`, `workspace_id`, `email`, `role`, `is_superuser`, `supabase_auth_user_id`).
- **`projects`**: Operational domains (e.g. `core-banking`).
- **`services`**: Microservices under reliability monitoring.
- **`documents`**: Operational runbooks, architecture specs, and postmortems.
- **`document_chunks`**: Text chunks with high-dimensional vector embeddings (`vector(1536)`).
- **`simulations`**: Reliability failure tests with execution telemetry.
- **`incidents`**: System outages and recovery plan tracking.
- **`evaluations`**: Quality and resilience scores.
- **`audit_logs`**: Append-only immutable operation trail.

---

## 6. Migration Commands & Safety Controls

```bash
# Verify current migration status (Read-only)
alembic current
alembic heads

# Apply all migrations to head (Requires MIGRATION_DATABASE_URL)
MIGRATION_DATABASE_URL=... alembic upgrade head

# Downgrades are strictly protected by a fail-closed guard.
# To prevent accidental data isolation removal, downgrading RLS migrations requires:
ALLOW_INSECURE_RLS_DOWNGRADE=true alembic downgrade -1
```
