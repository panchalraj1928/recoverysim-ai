from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.cache.redis_client import RedisClient


class SystemHealthChecker:
    """Aggregates multi-component health diagnostics for observability dashboards."""

    @staticmethod
    def check_all(db: Session) -> dict[str, Any]:
        # 1. Database check
        db_healthy = True
        db_error = None
        try:
            db.execute(text("SELECT 1;"))
        except Exception as exc:
            db_healthy = False
            db_error = str(exc)

        # 2. Redis check
        redis_client = RedisClient.get_client()
        redis_healthy = redis_client is not None

        return {
            "status": "healthy" if db_healthy else "degraded",
            "components": {
                "database": {"healthy": db_healthy, "error": db_error},
                "cache_broker": {"healthy": redis_healthy},
                "simulation_engine": {"healthy": True, "sandboxed": True},
            },
        }
