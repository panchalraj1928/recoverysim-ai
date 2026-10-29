# RecoverySim AI Backend

FastAPI-powered backend foundation for **RecoverySim AI**: an AI-assisted disaster recovery, reliability testing, incident analysis, and recovery verification platform.

## Architecture

The backend is organized into cleanly separated layers:
- `app/api/`: REST routing, API versioning (`/api/v1/`), dependency injection, and endpoints.
- `app/core/`: Pydantic settings, structured logging, custom exceptions, security primitives, and middleware.
- `app/db/`: SQLAlchemy 2.x session lifecycle, pgvector compatibility, base declarative models, and repository layer.
- `app/models/`: SQLAlchemy database entities (Workspace, Project, Service, Document, Runbook, Simulation, Incident, Evaluation, AuditLog).
- `app/schemas/`: Pydantic v2 schemas for validation, serialization, and API contracts.
- `app/services/`: Pure business logic orchestration.
- `app/rag/`: Retrieval-Augmented Generation pipeline (chunking, embeddings, vector store, retriever, citation extraction, guardrails).
- `app/llm/`: Native LangChain LCEL adapters and provider interfaces (Local, OpenAI, Gemini) with factory dispatch.
- `app/simulation/`: Controlled scenario registry, safety boundary enforcement, execution sandbox, and outcome collector.
- `app/recovery/`: Evidence-grounded recovery planning, mandatory human approval workflows, and post-action verification.
- `app/cache/`: Redis client and caching interfaces.
- `app/monitoring/`: Prometheus metrics, health checks, and tracing.

## Quick Start (Local Development)

```bash
cd backend
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env

# Start FastAPI development server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
- Interactive Swagger UI: [http://localhost:8000/docs](http://localhost:8000/docs)
- Health Check: [http://localhost:8000/api/v1/health](http://localhost:8000/api/v1/health)

## Running Tests & Checks

```bash
# Run full automated test suite
pytest -v

# Run end-to-end user journey test
pytest tests/e2e/test_demo_user_journey.py -v

# Run live PostgreSQL RLS and pgvector tests (requires running PostgreSQL container)
POSTGRES_TEST_DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5434/recoverysim_test" \
  pytest tests/security/test_postgres_rls.py -v

# Code formatting and linting
ruff check app tests
ruff format --check app tests

# Static type checking
mypy app/
```

## Database Migrations

```bash
# Generate a new migration
alembic revision --autogenerate -m "describe_change"

# Apply migrations using administrative credentials
MIGRATION_DATABASE_URL="postgresql+psycopg://postgres:postgres@localhost:5432/recoverysim" alembic upgrade head
```
