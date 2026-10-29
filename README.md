# RecoverySim AI

RecoverySim AI is an enterprise AI-assisted disaster recovery, chaos reliability testing, operational runbook knowledge synthesis, and automated recovery verification platform.

---

## Architecture Overview

The repository is structured as a unified monorepo:
- **Frontend**: Next.js 16 (App Router), React 19, Tailwind CSS (located in `app/`, `lib/`, `public/`).
- **Backend**: Python 3.12, FastAPI, SQLAlchemy 2.x, Alembic, Supabase PostgreSQL with `pgvector`, Redis, and Celery (located in `backend/`).
- **RAG & Resilience Pipeline**: Native LangChain LCEL integration, hybrid chunking, source-attributed citations, and sandboxed chaos simulations.
- **Security & Multi-Tenancy**: Zero-trust multi-tenant isolation enforced via PostgreSQL Row-Level Security (RLS) policies, session-scoped identity (`app.current_user_id`), and Supabase JWT claim verification.
- **Infrastructure & Observability**: Docker Compose, Prometheus metrics, Grafana dashboards, and Terraform cloud provisioning.

```text
recoverysim-ai/
├── app/                  # Next.js 16 web console (Dashboard, Onboarding, Auth)
├── backend/              # FastAPI application & LangChain RAG pipeline
│   ├── app/              # Core domain layers (api, rag, llm, simulation, db)
│   ├── alembic/          # Version-controlled schema migrations & RLS policies
│   ├── deploy/           # Container deployment configs (Postgres, Prometheus, Grafana)
│   └── tests/            # Unit, integration, security, and e2e test suites
├── infrastructure/       # Terraform cloud infrastructure
├── scripts/              # Lifecycle, test, and smoke-test execution scripts
├── compose.dev.yaml      # Reproducible local PostgreSQL (pgvector) dev stack
├── compose.test.yaml     # Isolated containerized test runner stack
└── compose.yaml          # Unified production stack
```

---

## Quick Start: Deterministic Local Demo (Zero External API Keys)

The project includes an offline, deterministic local provider (`LLM_PROVIDER=local`, `EMBEDDING_PROVIDER=local`) designed for instant, zero-cost evaluation, local development, and CI without requiring OpenAI or Google Gemini API keys.

### 1. Prerequisites
- **Node.js**: 20+ and npm
- **Python**: 3.12+
- **Docker**: Docker Compose v2 (optional for local SQLite mode, required for live pgvector / Redis)

### 2. Backend Setup
```bash
cd backend

# Activate existing Python virtual environment
source .venv/bin/activate

# Install dependencies (if setting up on a fresh machine)
pip install -r requirements.txt -r requirements-dev.txt

# Configure local development environment
cp .env.example .env
```

Ensure your `backend/.env` has local demo settings enabled:
```dotenv
ENVIRONMENT=development
DEBUG=true
AUTH_PROVIDER=auto
LLM_PROVIDER=local
EMBEDDING_PROVIDER=local
EMBEDDING_DIMENSIONS=1536
DATABASE_URL=sqlite:///./recoverysim_dev.db
SIMULATION_ENABLED=true
```

Start the FastAPI application:
```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
- Interactive Swagger UI: [http://localhost:8000/docs](http://localhost:8000/docs)
- Health Check: [http://localhost:8000/api/v1/health](http://localhost:8000/api/v1/health)

### 3. Frontend Setup
In a separate terminal from the repository root:
```bash
npm install
cp .env.example .env.local
npm run dev
```
Open [http://localhost:3000](http://localhost:3000) to view the web console.

---

## Step-by-Step Demo User Journey

This walkthrough exercises the complete end-to-end user journey across authentication, workspace provisioning, PDF runbook ingestion, vector search, grounded citations, and multi-tenant isolation.

### Step 1: Register an Operator and Provision a Workspace
```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "operator@resilience.io",
    "password": "SecurePassword123!",
    "full_name": "DevOps Lead",
    "workspace_name": "Production Resilience Ops"
  }'
```
*Response returns JWT `access_token` and the new `workspace_id`.*

### Step 2: Upload and Index an Operational Runbook (PDF or Markdown)
```bash
# Save access token from Step 1
TOKEN="<YOUR_ACCESS_TOKEN>"

# Upload a runbook document
curl -X POST http://localhost:8000/api/v1/documents/upload \
  -H "Authorization: Bearer $TOKEN" \
  -F "title=Postgres Disaster Recovery Runbook" \
  -F "file=@backend/tests/fixtures/sample_runbook.pdf"
```
*The ingestion pipeline parses the PDF text, segments chunks, generates 1536-dimensional embeddings, and stores indexed vector chunks.*

### Step 3: Verify Ingestion & Chunks
```bash
curl -X GET http://localhost:8000/api/v1/documents/<DOCUMENT_ID> \
  -H "Authorization: Bearer $TOKEN"
```
*Returns document metadata with indexed chunks, token counts, and cryptographic checksums.*

### Step 4: Ask an Answerable Operational Question
```bash
curl -X POST http://localhost:8000/api/v1/knowledge/query \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "How do you promote the read replica during primary node outage?",
    "top_k": 3
  }'
```
*Returns an evidence-grounded answer (`grounded: true`, `missing_evidence: false`) with structured source citations containing `document_id`, `chunk_index`, and verbatim text snippets.*

### Step 5: Ask an Unrelated Question (Insufficient-Evidence Behavior)
```bash
curl -X POST http://localhost:8000/api/v1/knowledge/query \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "What is the orbital trajectory calculation for satellite constellation uplink?",
    "top_k": 3
  }'
```
*Returns `grounded: false`, `missing_evidence: true`, `citations: []`, and a standardized "Insufficient operational evidence" explanation, preventing hallucinated answers.*

### Step 6: Trigger Sandboxed Chaos Simulation
```bash
curl -X POST http://localhost:8000/api/v1/simulations/trigger \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "project_id": "<PROJECT_ID>",
    "scenario_type": "service_unavailable",
    "parameters": {"target_service": "Checkout Gateway"}
  }'
```
*Executes a sandboxed, mock-only chaos drill in accordance with configured safety policies (`ALLOW_EXTERNAL_MUTATIONS=false`).*

---

## Local PostgreSQL + pgvector Stack (`compose.dev.yaml`)

For testing genuine PostgreSQL Row-Level Security policies and pgvector cosine distance indexing:

```bash
# 1. Start isolated PostgreSQL 16 + pgvector and Redis
docker compose -f compose.dev.yaml up -d

# 2. Run database migrations using administrative credentials
cd backend
source .venv/bin/activate
MIGRATION_DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/recoverysim" alembic upgrade head

# 3. Connect application using restricted runtime role (recovery_api)
DATABASE_URL="postgresql+psycopg://recovery_api:recovery_api_password@localhost:5432/recoverysim" uvicorn app.main:app --reload
```

---

## Configuration & Environment Variables Reference

| Variable | Default (Local Demo) | Production Purpose |
| :--- | :--- | :--- |
| `ENVIRONMENT` | `development` | Runtime environment (`development`, `testing`, `staging`, `production`). |
| `AUTH_PROVIDER` | `auto` | Authentication mode (`auto`, `supabase`, `local`). |
| `DATABASE_URL` | `sqlite:///./recoverysim_dev.db` | Application runtime connection pool (restricted `recovery_api` role). |
| `MIGRATION_DATABASE_URL` | — | Privileged connection URL used exclusively during `alembic upgrade`. |
| `LLM_PROVIDER` | `local` | Completion engine (`local`, `openai`, `gemini`). |
| `EMBEDDING_PROVIDER` | `local` | Vector embeddings engine (`local`, `openai`, `gemini`). |
| `EMBEDDING_DIMENSIONS` | `1536` | Dimension count matching pgvector `vector(1536)` schema. |
| `SIMULATION_ENABLED` | `true` | Enables or disables simulation drill engine. |
| `ALLOW_EXTERNAL_MUTATIONS` | `false` | Zero-trust invariant: forbids arbitrary production mutations. |
| `SIMULATION_SANDBOX_STRICT`| `true` | Enforces parameter constraints and sandbox boundaries. |
| `JWT_SECRET_KEY` | *(dev secret)* | Cryptographic HMAC-SHA256 signing secret for local JWT tokens. |

---

## Testing & Quality Assurance

```bash
# Run full automated test suite (in-memory SQLite test engine)
./scripts/test-backend.sh

# Run end-to-end demo user journey test
source backend/.venv/bin/activate
pytest backend/tests/e2e/test_demo_user_journey.py -v

# Run live PostgreSQL Row-Level Security & pgvector tests
POSTGRES_TEST_DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5434/recoverysim_test" \
  pytest backend/tests/security/test_postgres_rls.py -v

# Linting and formatting checks
cd backend
ruff check app tests
ruff format --check app tests
mypy app/

# Frontend validation
cd ..
npm run lint
npx tsc --noEmit
```

---

## Known Limitations & Architecture Notes

1. **SQLite vs PostgreSQL pgvector**:
   - In local SQLite mode, vector embeddings are persisted as JSON arrays, and retrieval falls back to deterministic chunk index sorting.
   - Genuine HNSW cosine similarity distance searches (`<=>`) require PostgreSQL 16 with the `pgvector` extension enabled.
2. **Embedding Dimension Compatibility**:
   - The PostgreSQL vector schema is pinned to `vector(1536)` (matching OpenAI `text-embedding-3-small` and Local deterministic provider).
   - Google Gemini `text-embedding-004` natively outputs 768 dimensions and is rejected at the `EmbeddingService` boundary with `LLM_EMBEDDING_DIMENSION_MISMATCH` (HTTP 502) to prevent silent database truncation or zero-padding.
3. **External Mutations**:
   - RecoverySim AI strictly enforces human-in-the-loop authorization. Automated execution of external mutating commands against production cloud resources is disabled by design.

---

## Recommended Portfolio UI Screenshots

To best showcase RecoverySim AI for product demonstrations and portfolio presentations, capture the following five views:

1. **Zero-Trust Resilience Landing Page (`http://localhost:3000/`)**:
   - **Visuals**: Dark-mode glassmorphic hero section, animated gradient badge, feature overview, and clean navigation headers (`Start Free Workspace`, `Sign In`).
   - **Key Story**: Highlights automated disaster recovery, chaos resilience orchestration, and enterprise security.
2. **Multi-Tenant Onboarding Wizard (`http://localhost:3000/onboarding`)**:
   - **Visuals**: Workspace name & slug configuration form, organization scope selector, and real-time validation alerts.
   - **Key Story**: Demonstrates isolated tenant provisioning and cryptographic claim linking.
3. **Resilient Workspace Console Dashboard (`http://localhost:3000/dashboard`)**:
   - **Visuals**: Active session metadata (Supabase identity, internal role, workspace scope), live session refresh button, security controls checklist (PostgreSQL RLS, immutability triggers, transaction-local tenant context), and Chaos Engine standby indicator.
   - **Key Story**: Proves active multi-tenant isolation, defense-in-depth security, and authenticated operational status.
4. **Interactive OpenAPI / Swagger Documentation (`http://localhost:8000/docs`)**:
   - **Visuals**: Clean FastAPI Swagger UI detailing `/documents/upload`, `/knowledge/query`, `/simulations/trigger`, and `/recovery/plans`.
   - **Key Story**: Shows comprehensive REST API design, strict Pydantic v2 schemas, and security scopes.
5. **RAG Citations & Recovery Verification Modal**:
   - **Visuals**: Knowledge query response side-by-side with verified source citations (document title, chunk index, similarity score, and verbatim runbook excerpt).
   - **Key Story**: Demonstrates evidence-grounded generative AI and anti-hallucination guardrails.

---

## License
See [LICENSE](LICENSE) for details.
