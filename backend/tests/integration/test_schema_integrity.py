import importlib.util
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command
from app.core.config import settings
from app.db.models import Base


def test_schema_models_integrity():
    """Verifies that all 11 models are registered and have explicit foreign keys on workspace_id."""
    tables = Base.metadata.tables

    expected_tables = {
        "workspaces",
        "users",
        "projects",
        "services",
        "documents",
        "document_chunks",
        "runbooks",
        "simulations",
        "incidents",
        "evaluations",
        "audit_logs",
    }
    assert expected_tables.issubset(set(tables.keys())), (
        f"Missing tables: {expected_tables - set(tables.keys())}"
    )

    # Verify that every tenant entity has an explicit ForeignKey to workspaces.id
    tenant_tables = expected_tables - {"workspaces"}
    for tbl_name in tenant_tables:
        table = tables[tbl_name]
        assert "workspace_id" in table.columns, f"Table {tbl_name} is missing workspace_id column"

        col = table.columns["workspace_id"]
        fk_targets = [fk.target_fullname for fk in col.foreign_keys]
        assert "workspaces.id" in fk_targets, (
            f"Table {tbl_name}.workspace_id missing FK to workspaces.id (found: {fk_targets})"
        )

        # Check cascade ondelete
        fk = next(fk for fk in col.foreign_keys if fk.target_fullname == "workspaces.id")
        assert fk.ondelete.upper() == "CASCADE", (
            f"Table {tbl_name}.workspace_id ondelete is not CASCADE"
        )


def test_service_table_workspace_isolation():
    """Verifies that services table has direct workspace_id with index and FK."""
    services = Base.metadata.tables["services"]
    assert "workspace_id" in services.columns
    assert "project_id" in services.columns
    assert len(services.columns["workspace_id"].foreign_keys) > 0


def test_document_chunks_embedding_dimension():
    """Verifies document_chunks embedding column configuration."""
    chunks = Base.metadata.tables["document_chunks"]
    assert "embedding" in chunks.columns
    col = chunks.columns["embedding"]
    # Check CompatibleVector dimension
    assert hasattr(col.type, "dim")
    assert col.type.dim == 1536


def test_migration_script_validity():
    """Verifies that Alembic migration script imports cleanly and defines upgrade/downgrade."""
    versions_dir = Path(__file__).parents[2] / "alembic" / "versions"
    migration_files = list(versions_dir.glob("*.py"))
    assert len(migration_files) >= 1, "No migration scripts found in alembic/versions"

    for script_path in migration_files:
        spec = importlib.util.spec_from_file_location(script_path.stem, script_path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        assert hasattr(module, "revision")
        assert hasattr(module, "upgrade")
        assert hasattr(module, "downgrade")
        assert callable(module.upgrade)
        assert callable(module.downgrade)


def test_alembic_migration_execution_on_test_db(tmp_path):
    """Executes the migration against a clean temporary SQLite database to verify schema execution."""
    test_db_path = tmp_path / "migration_test.db"
    test_db_url = f"sqlite:///{test_db_path}"

    backend_dir = Path(__file__).parents[2]
    alembic_ini_path = backend_dir / "alembic.ini"

    cfg = Config(str(alembic_ini_path))
    cfg.set_main_option("sqlalchemy.url", test_db_url)
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("version_locations", str(backend_dir / "alembic" / "versions"))

    # 1. Run upgrade head on the isolated test SQLite database
    command.upgrade(cfg, "head")

    # 2. Inspect created tables
    engine = create_engine(test_db_url)
    inspector = inspect(engine)
    created_tables = set(inspector.get_table_names())

    expected_tables = {
        "workspaces",
        "users",
        "projects",
        "services",
        "documents",
        "document_chunks",
        "runbooks",
        "simulations",
        "incidents",
        "evaluations",
        "audit_logs",
    }
    assert expected_tables.issubset(created_tables), (
        f"Tables missing after migration: {expected_tables - created_tables}"
    )

    # 3. Verify downgrade
    command.downgrade(cfg, "base")
    inspector = inspect(engine)
    remaining_tables = set(inspector.get_table_names()) - {"alembic_version"}
    assert len(remaining_tables) == 0, f"Tables remained after downgrade: {remaining_tables}"


def test_rls_policies_static_correctness():
    """Statically verifies the correctness and safety of rls_policies.sql against models."""
    backend_dir = Path(__file__).parents[2]
    rls_sql_path = backend_dir / "scripts" / "rls_policies.sql"
    assert rls_sql_path.exists(), "rls_policies.sql not found"

    sql_content = rls_sql_path.read_text(encoding="utf-8")

    # 1. Verify workspaces policy references 'id', NOT 'workspace_id'
    assert "public.is_workspace_member(id)" in sql_content
    assert "workspaces (workspace_id)" not in sql_content

    # 2. Verify all other entities reference 'workspace_id'
    tenant_entities = [
        "users",
        "projects",
        "services",
        "documents",
        "document_chunks",
        "runbooks",
        "simulations",
        "incidents",
        "evaluations",
        "audit_logs",
    ]
    for entity in tenant_entities:
        assert f"ALTER TABLE public.{entity} ENABLE ROW LEVEL SECURITY;" in sql_content
        assert "public.is_workspace_member(workspace_id)" in sql_content

    # 3. Verify function security & search_path pinning
    assert "SET search_path = public, pg_temp" in sql_content
    assert "REVOKE ALL ON FUNCTION public.get_current_user_id() FROM PUBLIC;" in sql_content
    assert "REVOKE ALL ON FUNCTION public.is_workspace_member(text) FROM PUBLIC;" in sql_content

    # 4. Verify users model has is_superuser and is_active columns
    users_table = Base.metadata.tables["users"]
    assert "is_superuser" in users_table.columns
    assert "is_active" in users_table.columns
    assert "users.is_superuser = true" in sql_content
    assert "users.is_active = true" in sql_content

    # 5. Verify audit_logs immutability (only SELECT and INSERT, no UPDATE or DELETE)
    assert "CREATE POLICY audit_logs_select_policy" in sql_content
    assert "CREATE POLICY audit_logs_insert_policy" in sql_content
    assert "audit_logs_update_policy" not in sql_content
    assert "audit_logs_delete_policy" not in sql_content


def test_alembic_remote_migration_fails_closed_when_migration_url_missing(monkeypatch):
    """
    Verifies that Alembic fails closed with RuntimeError when attempting remote migrations
    without the MIGRATION_DATABASE_URL environment variable.
    Does NOT connect to any database.
    """
    backend_dir = Path(__file__).parents[2]
    alembic_ini_path = backend_dir / "alembic.ini"
    cfg = Config(str(alembic_ini_path))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("version_locations", str(backend_dir / "alembic" / "versions"))
    cfg.set_main_option("sqlalchemy.url", "")

    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql+psycopg://db.example.com/postgres")
    monkeypatch.delenv("MIGRATION_DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError) as exc_info:
        command.upgrade(cfg, "head")

    assert "MIGRATION_DATABASE_URL environment variable is required for remote migrations" in str(
        exc_info.value
    )


def test_alembic_remote_migration_fails_closed_when_using_recovery_api_role(monkeypatch):
    """
    Verifies that Alembic fails closed with RuntimeError when MIGRATION_DATABASE_URL
    uses the restricted 'recovery_api' runtime role.
    Does NOT connect to any database.
    """
    backend_dir = Path(__file__).parents[2]
    alembic_ini_path = backend_dir / "alembic.ini"
    cfg = Config(str(alembic_ini_path))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("version_locations", str(backend_dir / "alembic" / "versions"))
    cfg.set_main_option("sqlalchemy.url", "")

    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql+psycopg://db.example.com/postgres")
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL", "postgresql+psycopg://recovery_api:secret@db.example.com/postgres"
    )

    with pytest.raises(RuntimeError) as exc_info:
        command.upgrade(cfg, "head")

    assert "cannot use the restricted 'recovery_api' role" in str(exc_info.value)


def test_alembic_programmatic_remote_migration_fails_with_recovery_api():
    """
    Verifies that programmatic Alembic config pointing to a remote DB with recovery_api fails closed.
    Does NOT connect to any database.
    """
    backend_dir = Path(__file__).parents[2]
    alembic_ini_path = backend_dir / "alembic.ini"
    cfg = Config(str(alembic_ini_path))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    cfg.set_main_option("version_locations", str(backend_dir / "alembic" / "versions"))
    cfg.set_main_option(
        "sqlalchemy.url", "postgresql+psycopg://recovery_api:pass@remote.db.com/prod"
    )

    with pytest.raises(RuntimeError) as exc_info:
        command.upgrade(cfg, "head")

    assert "cannot use the restricted 'recovery_api' role" in str(exc_info.value)


def test_rls_migration_metadata_and_policies():
    """
    Verifies that the RLS migration revision c4a1e8f29d10 has valid chain linkage,
    applies RLS to all 11 tables, and defines all required security functions and triggers.
    """
    versions_dir = Path(__file__).parents[2] / "alembic" / "versions"
    rls_migration_file = next(versions_dir.glob("*_add_rls_policies_and_triggers.py"))
    spec = importlib.util.spec_from_file_location(rls_migration_file.stem, rls_migration_file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.revision == "c4a1e8f29d10"
    assert module.down_revision == "3b98c1f0d23a"

    source = rls_migration_file.read_text(encoding="utf-8")
    assert "recovery_api" in source
    assert "CREATE ROLE recovery_api WITH LOGIN NOINHERIT" in source
    assert "enforce_user_immutability_and_roles" in source
    assert "trg_enforce_user_immutability" in source
    assert "bootstrap_initial_workspace" in source
    assert "get_current_user_id" in source
    assert "is_workspace_member" in source

    tenant_tables = [
        "workspaces",
        "users",
        "projects",
        "services",
        "documents",
        "document_chunks",
        "runbooks",
        "simulations",
        "incidents",
        "evaluations",
        "audit_logs",
    ]
    for tbl in tenant_tables:
        assert f"ALTER TABLE public.{tbl} ENABLE ROW LEVEL SECURITY;" in source


def test_rls_migration_downgrade_guarded(monkeypatch):
    """
    Verifies that the RLS migration downgrade raises RuntimeError on PostgreSQL
    unless ALLOW_INSECURE_RLS_DOWNGRADE=true is explicitly set.
    """
    versions_dir = Path(__file__).parents[2] / "alembic" / "versions"
    rls_migration_file = next(versions_dir.glob("*_add_rls_policies_and_triggers.py"))
    spec = importlib.util.spec_from_file_location(rls_migration_file.stem, rls_migration_file)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    mock_bind = MagicMock()
    mock_bind.dialect.name = "postgresql"
    monkeypatch.setattr(module.op, "get_bind", lambda: mock_bind)

    # 1. Without env var: must raise RuntimeError
    monkeypatch.delenv("ALLOW_INSECURE_RLS_DOWNGRADE", raising=False)
    with pytest.raises(RuntimeError) as exc_info:
        module.downgrade()
    assert "CRITICAL SECURITY GUARD" in str(exc_info.value)
    assert "ALLOW_INSECURE_RLS_DOWNGRADE=true" in str(exc_info.value)

    # 2. With env var: executes downgrade cleanly
    monkeypatch.setenv("ALLOW_INSECURE_RLS_DOWNGRADE", "true")
    executed_sql = []
    monkeypatch.setattr(module.op, "execute", lambda sql: executed_sql.append(sql))
    module.downgrade()
    assert any("DISABLE ROW LEVEL SECURITY" in sql for sql in executed_sql)
    assert any(
        "DROP TRIGGER IF EXISTS trg_enforce_user_immutability" in sql for sql in executed_sql
    )
