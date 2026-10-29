#!/usr/bin/env bash
set -euo pipefail

# RecoverySim AI - Run Backend Test Suite
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="${ROOT_DIR}/backend"
VENV_PYTHON="${BACKEND_DIR}/.venv/bin/python"

if [ ! -f "${VENV_PYTHON}" ]; then
    echo "Error: Python interpreter not found at ${VENV_PYTHON}"
    exit 1
fi

echo "=== [RecoverySim AI] Running Backend Tests ==="
cd "${BACKEND_DIR}"

export ENVIRONMENT=testing
export TESTING=true
export DATABASE_URL="sqlite:///:memory:"
export JWT_SECRET_KEY="test-secret-key-minimum-32-characters-length!"

"${VENV_PYTHON}" -m pytest -v --durations=10 "$@"
