import os
from pathlib import Path
from unittest.mock import MagicMock

import yaml  # type: ignore[import-untyped]

from scripts.wait_for_dependencies import wait_for_db


def test_compose_dev_syntax_and_services():
    """
    Verifies that compose.dev.yaml correctly defines a reproducible, secure local
    development environment with PostgreSQL + pgvector and the restricted recovery_api role.
    """
    repo_root = Path(__file__).parents[2].parent
    compose_path = repo_root / "compose.dev.yaml"
    assert compose_path.exists(), "compose.dev.yaml not found at repository root"

    compose_data = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    services = compose_data.get("services", {})

    # 1. db service assertions
    assert "db" in services, "compose.dev.yaml must define a 'db' service"
    db_service = services["db"]
    assert db_service["image"] == "pgvector/pgvector:pg16"
    assert "healthcheck" in db_service
    health_test = " ".join(db_service["healthcheck"]["test"])
    assert "pg_isready" in health_test

    # Volume mounts for persistence and initialization
    volumes = db_service.get("volumes", [])
    has_data_vol = any("postgres-dev-data:/var/lib/postgresql/data" in v for v in volumes)
    assert has_data_vol, "db service must mount postgres-dev-data volume for persistence"

    has_init_script = any("init-dev-db.sh:/docker-entrypoint-initdb.d" in v for v in volumes)
    assert has_init_script, "db service must mount init-dev-db.sh into /docker-entrypoint-initdb.d/"

    # Volumes section declaration
    assert "postgres-dev-data" in compose_data.get("volumes", {}), (
        "postgres-dev-data volume must be declared under root volumes"
    )

    # 2. backend service dependencies and readiness
    assert "backend" in services
    backend_service = services["backend"]
    depends_on = backend_service.get("depends_on", {})
    assert "db" in depends_on
    assert depends_on["db"]["condition"] == "service_healthy"
    assert "redis" in depends_on
    assert depends_on["redis"]["condition"] == "service_healthy"

    # Runtime role usage
    env_vars = backend_service.get("environment", [])
    db_url_env = next((e for e in env_vars if e.startswith("DATABASE_URL=")), "")
    assert "recovery_api" in db_url_env, (
        "backend DATABASE_URL must default to the restricted 'recovery_api' role"
    )
    assert "postgres:postgres" not in db_url_env, (
        "backend DATABASE_URL must not use superuser 'postgres:postgres'"
    )

    # Command executes wait_for_dependencies
    cmd = " ".join(backend_service.get("command", []))
    assert "wait_for_dependencies.py" in cmd, (
        "backend command must wait for database readiness via wait_for_dependencies.py"
    )


def test_init_dev_db_script_integrity():
    """
    Verifies that backend/deploy/postgres/init-dev-db.sh enforces least privilege
    and enables vector extension without hardcoding secrets.
    """
    backend_dir = Path(__file__).parents[2]
    script_path = backend_dir / "deploy" / "postgres" / "init-dev-db.sh"
    assert script_path.exists(), "init-dev-db.sh not found"

    # Check executable bit
    assert os.access(script_path, os.X_OK), "init-dev-db.sh must be executable"

    content = script_path.read_text(encoding="utf-8")
    assert "CREATE EXTENSION IF NOT EXISTS vector;" in content
    assert "CREATE ROLE recovery_api" in content
    assert "ALTER ROLE recovery_api NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;" in content
    assert "NOINHERIT" in content
    assert "GRANT CONNECT ON DATABASE" in content
    assert "RECOVERY_API_DB_PASSWORD" in content


def test_wait_for_db_readiness_logic():
    """
    Verifies that wait_for_db handles connection success and failure retries correctly.
    """
    # 1. Success case
    mock_engine_success = MagicMock()
    mock_conn = MagicMock()
    mock_engine_success.connect.return_value.__enter__.return_value = mock_conn

    assert wait_for_db(max_retries=2, delay=0.001, target_engine=mock_engine_success) is True
    assert mock_engine_success.connect.call_count == 1

    # 2. Failure retry case
    mock_engine_fail = MagicMock()
    mock_engine_fail.connect.side_effect = RuntimeError("Connection refused")

    assert wait_for_db(max_retries=2, delay=0.001, target_engine=mock_engine_fail) is False
    assert mock_engine_fail.connect.call_count == 2
