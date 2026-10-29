#!/usr/bin/env bash
set -euo pipefail

# RecoverySim AI - Start Local Development Environment (macOS/Linux)
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "=== [RecoverySim AI] Starting Development Environment ==="

# Check if docker is available to start supporting services (PostgreSQL & Redis)
if command -v docker >/dev/null 2>&1; then
    echo "Starting background services (PostgreSQL + pgvector & Redis) via compose.dev.yaml..."
    docker compose -f "${ROOT_DIR}/compose.dev.yaml" up -d db redis || true
else
    echo "Docker not found; skipping containerized PostgreSQL & Redis. Ensure local services are running if needed."
fi

# Check backend Python virtual environment
if [ -d "${ROOT_DIR}/backend/.venv" ]; then
    echo "Activating backend virtual environment..."
    source "${ROOT_DIR}/backend/.venv/bin/activate"
else
    echo "Error: backend/.venv not found. Please create it first:"
    echo "  python3.12 -m venv backend/.venv"
    exit 1
fi

echo "Backend ready."
echo "To apply database migrations as administrator (first time or schema changes):"
echo "  cd backend && MIGRATION_DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/recoverysim alembic upgrade head"
echo "To start FastAPI backend (connects using restricted recovery_api role):"
echo "  cd backend && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000"
echo "To start Next.js frontend:"
echo "  npm run dev"
