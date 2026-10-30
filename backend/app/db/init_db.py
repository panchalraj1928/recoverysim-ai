from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import logger
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import engine
from app.models.user import User
from app.models.workspace import Workspace


def init_db(db: Session | None = None) -> None:
    """
    Initializes database extensions (pgvector), verifies schema,
    and bootstraps default development workspace and admin user if needed.
    Strictly disabled in production so runtime workers never run DDL or seed dev credentials.
    """
    if settings.ENVIRONMENT not in ("development", "testing"):
        logger.info("Skipping init_db in non-development environment.")
        return

    # 1. Enable pgvector extension if connected to PostgreSQL
    if engine.dialect.name == "postgresql":
        try:
            with engine.connect() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
                conn.commit()
                logger.info("Successfully ensured pgvector extension is enabled.")
        except Exception as exc:
            logger.warning(
                f"Could not automatically create 'vector' extension (may require superuser permissions in Supabase): {exc}"
            )

    # 2. In testing or local SQLite development, ensure tables are created
    if settings.ENVIRONMENT in ("development", "testing") or engine.dialect.name == "sqlite":
        Base.metadata.create_all(bind=engine)
        logger.info("Database tables verified.")

    # 3. Seed default workspace and admin if a session is provided
    if db:
        seed_initial_data(db)


def seed_initial_data(db: Session) -> None:
    """Seeds a default workspace and admin account if none exist (development/testing only)."""
    if settings.ENVIRONMENT not in ("development", "testing"):
        return
    existing_ws = db.query(Workspace).filter(Workspace.slug == "default").first()
    if not existing_ws:
        ws = Workspace(
            name="Default Workspace",
            slug="default",
            description="Default workspace for RecoverySim AI development",
        )
        db.add(ws)
        db.commit()
        db.refresh(ws)
        logger.info(f"Created default workspace: {ws.id}")
    else:
        ws = existing_ws

    existing_admin = db.query(User).filter(User.email == "admin@recoverysim.ai").first()
    if not existing_admin:
        admin = User(
            workspace_id=ws.id,
            email="admin@recoverysim.ai",
            hashed_password=hash_password("admin123456"),
            full_name="Default System Administrator",
            role="admin",
            is_active=True,
            is_superuser=True,
        )
        db.add(admin)
        db.commit()
        logger.info(f"Created initial admin user: {admin.email}")
