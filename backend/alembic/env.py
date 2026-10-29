import os
import sys
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

# Ensure backend root is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.config import normalize_database_url, settings
from app.db.models import Base

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Set target metadata for 'autogenerate' support
target_metadata = Base.metadata

# Resolve effective migration URL with fail-closed validation for remote databases
configured_url = config.get_main_option("sqlalchemy.url")
is_placeholder = (
    not configured_url
    or configured_url
    in (
        "postgresql+psycopg://postgres:postgres@localhost:5432/postgres",
        "postgresql+psycopg://recovery_api:recovery_api_password@localhost:5432/recoverysim",
    )
)

migration_url = os.getenv("MIGRATION_DATABASE_URL")

if migration_url:
    migration_url = normalize_database_url(migration_url)
    if "recovery_api" in migration_url:
        raise RuntimeError(
            "FATAL: MIGRATION_DATABASE_URL cannot use the restricted 'recovery_api' role. "
            "Migrations require administrative DDL privileges (e.g., 'postgres')."
        )
    config.set_main_option("sqlalchemy.url", migration_url.replace("%", "%%"))
elif is_placeholder:
    is_remote = not settings.DATABASE_URL.startswith("sqlite")
    if is_remote:
        raise RuntimeError(
            "FATAL: MIGRATION_DATABASE_URL environment variable is required for remote migrations. "
            "Refusing to execute migrations with routine application credentials."
        )
    config.set_main_option("sqlalchemy.url", settings.DATABASE_URL.replace("%", "%%"))
else:
    if not configured_url.startswith("sqlite") and "recovery_api" in configured_url:
        raise RuntimeError(
            "FATAL: Migration database URL cannot use the restricted 'recovery_api' role."
        )


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = config.get_main_option("sqlalchemy.url")
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
