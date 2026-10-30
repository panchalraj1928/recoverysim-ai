import redis

from app.core.config import settings
from app.core.logging import logger


class RedisClient:
    """Thread-safe Redis client wrapper with graceful fallback if broker is unreachable."""

    _instance: redis.Redis | None = None

    @classmethod
    def get_client(cls) -> redis.Redis | None:
        if cls._instance is None:
            try:
                client = redis.from_url(
                    settings.REDIS_URL,
                    decode_responses=True,
                    socket_connect_timeout=2.0,
                    socket_timeout=2.0,
                    health_check_interval=30,
                )
                client.ping()
                cls._instance = client
                logger.info("Successfully connected to Redis broker.")
            except Exception as exc:
                logger.warning(f"Redis is unavailable; proceeding without background cache: {exc}")
                return None
        return cls._instance

    @classmethod
    def set(cls, key: str, value: str, expire: int | None = None) -> bool:
        client = cls.get_client()
        if client:
            try:
                client.set(key, value, ex=expire)
                return True
            except Exception:
                return False
        return False

    @classmethod
    def get(cls, key: str) -> str | None:
        client = cls.get_client()
        if client:
            try:
                val = client.get(key)
                return str(val) if val is not None else None
            except Exception:
                return None
        return None
