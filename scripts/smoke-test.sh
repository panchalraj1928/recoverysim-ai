#!/usr/bin/env bash
set -euo pipefail

# RecoverySim AI - Smoke Test against running backend API
API_URL="${1:-http://localhost:8000/api/v1}"

echo "=== [RecoverySim AI] Running API Smoke Tests against ${API_URL} ==="

echo -n "Checking /health: "
HEALTH_RESP=$(curl -s -f "${API_URL}/health" || echo "FAIL")
if [[ "${HEALTH_RESP}" == *"status"* ]]; then
    echo "OK -> ${HEALTH_RESP}"
else
    echo "FAILED: ${HEALTH_RESP}"
    exit 1
fi

echo -n "Checking /readiness: "
READY_RESP=$(curl -s -f "${API_URL}/readiness" || echo "FAIL")
if [[ "${READY_RESP}" == *"status"* ]]; then
    echo "OK -> ${READY_RESP}"
else
    echo "FAILED: ${READY_RESP}"
    exit 1
fi

echo "=== Smoke tests passed successfully ==="
