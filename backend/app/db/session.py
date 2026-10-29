from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, Pool, QueuePool

from app.core.config import settings
from app.core.logging import logger

connect_args: dict[str, Any] = {}
pool_cls: type[Pool] = QueuePool

if settings.DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False
    pool_cls = NullPool
    engine = create_engine(
        settings.DATABASE_URL,
        connect_args=connect_args,
        poolclass=pool_cls,
        echo=settings.DB_ECHO,
    )
else:
    db_url_lower = settings.DATABASE_URL.lower()
    if ":6543/" in db_url_lower or "pooler.supabase.com" in db_url_lower:
        # Disable server-side prepared statements when routing through Supavisor / PgBouncer transaction poolers
        connect_args["prepare_threshold"] = None
    if (
        "supabase.co" in db_url_lower or "pooler.supabase.com" in db_url_lower
    ) and "sslmode=" not in db_url_lower:
        connect_args["sslmode"] = "require"

    engine = create_engine(
        settings.DATABASE_URL,
        connect_args=connect_args,
        poolclass=pool_cls,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
        pool_pre_ping=True,
        echo=settings.DB_ECHO,
    )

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
    user_id = session.info.get("current_user_id")
    if user_id and connection.dialect.name == "postgresql":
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
