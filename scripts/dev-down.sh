#!/usr/bin/env bash
set -euo pipefail

# RecoverySim AI - Stop Local Development Services
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "=== [RecoverySim AI] Stopping Development Services ==="
if command -v docker >/dev/null 2>&1; then
    docker compose -f "${ROOT_DIR}/compose.dev.yaml" down --remove-orphans || true
fi
echo "Development services stopped."
