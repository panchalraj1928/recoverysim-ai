import os
from collections.abc import Generator
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, QueuePool

from app.core.config import normalize_database_url, settings
from app.core.logging import logger


def _qualify_supabase_pooler_url(raw_url: str, supabase_url: str | None = None) -> str:
    """
    Ensures Supavisor pooler connection URLs (*.pooler.supabase.com) include the
    required '.<project_ref>' suffix on the PostgreSQL username when SUPABASE_URL is configured.
    """
    normalized = normalize_database_url(raw_url)
    if "pooler.supabase.com" not in normalized.lower():
        return normalized

    supa_target = (supabase_url if supabase_url is not None else settings.SUPABASE_URL).strip()
    if not supa_target:
        return normalized

    supa_host = (urlsplit(supa_target).hostname or "").lower()
    if not supa_host.endswith(".supabase.co"):
        return normalized

    project_ref = supa_host.split(".")[0]
    if not project_ref or project_ref == "placeholder":
        return normalized

    try:
        parsed = make_url(normalized)
        if parsed.username and "." not in parsed.username:
            parsed = parsed.set(username=f"{parsed.username}.{project_ref}")
            return parsed.render_as_string(hide_password=False)
    except Exception:
        return normalized
    return normalized


def build_engine(
    database_url: str | None = None,
    *,
    is_serverless: bool | None = None,
) -> Engine:
    """
    Constructs a SQLAlchemy Engine with serverless-safe connection pooling.
    - SQLite uses NullPool with check_same_thread=False.
    - PostgreSQL over Vercel Serverless or Supavisor/PgBouncer transaction poolers (:6543 / pooler.supabase.com)
      uses NullPool with prepare_threshold=None to prevent connection exhaustion and prepared statement collisions.
    - Dedicated PostgreSQL servers (:5432 in Docker/VMs) use bounded QueuePool.
    """
    raw_url = _qualify_supabase_pooler_url(database_url or settings.DATABASE_URL)
    connect_args: dict[str, Any] = {}

    if raw_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        return create_engine(
            raw_url,
            connect_args=connect_args,
            poolclass=NullPool,
            echo=settings.DB_ECHO,
        )

    db_url_lower = raw_url.lower()
    uses_transaction_pooler = ":6543/" in db_url_lower or "pooler.supabase.com" in db_url_lower
    serverless_runtime = (
        is_serverless
        if is_serverless is not None
        else bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
    )

    if uses_transaction_pooler or serverless_runtime:
        # Disable server-side prepared statements for Supavisor / PgBouncer transaction pooling
        connect_args["prepare_threshold"] = None

    if (
        "supabase.co" in db_url_lower or "pooler.supabase.com" in db_url_lower
    ) and "sslmode=" not in db_url_lower:
        connect_args["sslmode"] = "require"

    if serverless_runtime or uses_transaction_pooler or settings.DB_POOL_SIZE <= 0:
        return create_engine(
            raw_url,
            connect_args=connect_args,
            poolclass=NullPool,
            echo=settings.DB_ECHO,
        )

    return create_engine(
        raw_url,
        connect_args=connect_args,
        poolclass=QueuePool,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_RECYCLE if hasattr(settings, "DB_RECYCLE") else settings.DB_POOL_RECYCLE,
        pool_pre_ping=True,
        echo=settings.DB_ECHO,
    )


engine = build_engine()

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
)


@event.listens_for(Session, "after_begin")
def set_rls_transaction_context(session: Session, transaction: Any, connection: Any) -> None:
    """
    Ensures 'app.current_user_id' is reliably applied to the PostgreSQL connection
    for every transaction boundary (including after commits/rollbacks within the request lifecycle).
    Uses is_local=true so the setting automatically resets when the connection returns to the pool.
    """
    if connection.dialect.name != "postgresql":
        return

    engine_url_str = str(connection.engine.url).lower()
    if "://postgres." in engine_url_str and "pooler.supabase.com" in engine_url_str:
        connection.execute(text("SET LOCAL ROLE recovery_api"))

    user_id = session.info.get("current_user_id")
    if user_id:
        connection.execute(
            text("SELECT set_config('app.current_user_id', :uid, true)"),
            {"uid": user_id},
        )


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency yielding a thread-safe database session.
    Automatically handles rollback on exceptions and cleanup on exit.
    """
    db = SessionLocal()
    try:
        yield db
    except Exception as exc:
        db.rollback()
        logger.error(f"Database session rolled back due to error: {exc}")
        raise
    finally:
        db.close()
