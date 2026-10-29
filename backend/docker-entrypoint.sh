#!/usr/bin/env bash
set -e

# Run optional database migrations if configured
if [ "${RUN_MIGRATIONS:-false}" = "true" ]; then
    echo "Running Alembic migrations..."
    alembic upgrade head
fi

exec "$@"
