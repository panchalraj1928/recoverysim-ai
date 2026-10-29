import time
from collections import defaultdict
from threading import Lock

from app.cache.redis_client import RedisClient
from app.core.exceptions import RateLimitExceededError


class SlidingWindowRateLimiter:
    """
    Sliding-window rate limiter for API endpoints.
    Uses Redis when available, with a thread-safe in-memory fallback.
    """

    def __init__(self):
        self._memory_store: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()

    def check_rate_limit(
        self,
        key: str,
        max_requests: int = 10,
        window_seconds: int = 60,
    ) -> None:
        """
        Enforces sliding-window rate limit. Raises RateLimitExceededError if limit is breached.
        """
        now = time.time()
        redis_client = RedisClient.get_client()

        if redis_client:
            try:
                redis_key = f"ratelimit:{key}"
                pipe = redis_client.pipeline()
                pipe.zremrangebyscore(redis_key, 0, now - window_seconds)
                pipe.zadd(redis_key, {str(now): now})
                pipe.zcard(redis_key)
                pipe.expire(redis_key, window_seconds + 5)
                results = pipe.execute()
                count = results[2]

                if count > max_requests:
                    oldest = redis_client.zrange(redis_key, 0, 0, withscores=True)
                    if oldest:
                        oldest_ts = float(oldest[0][1])
                        retry_after = max(1, int(oldest_ts + window_seconds - now))
                    else:
                        retry_after = window_seconds
                    raise RateLimitExceededError(
                        message=f"Rate limit exceeded. Maximum {max_requests} requests per {window_seconds}s allowed.",
                        retry_after_seconds=retry_after,
                        details={"max_requests": max_requests, "window_seconds": window_seconds},
                    )
                return
            except RateLimitExceededError:
                raise
            except Exception:
                # Fall through to memory store if Redis operation encounters network/broker issues
                pass

        # In-memory sliding window
        with self._lock:
            timestamps = self._memory_store[key]
            cutoff = now - window_seconds
            valid_timestamps = [t for t in timestamps if t > cutoff]

            if len(valid_timestamps) >= max_requests:
                oldest_time = valid_timestamps[0]
                retry_after = max(1, int(oldest_time + window_seconds - now))
                self._memory_store[key] = valid_timestamps
                raise RateLimitExceededError(
                    message=f"Rate limit exceeded. Maximum {max_requests} requests per {window_seconds}s allowed.",
                    retry_after_seconds=retry_after,
                    details={"max_requests": max_requests, "window_seconds": window_seconds},
                )

            valid_timestamps.append(now)
            self._memory_store[key] = valid_timestamps

    def reset(self, key: str | None = None) -> None:
        """Resets rate limit tracking (useful for test isolation)."""
        with self._lock:
            if key:
                self._memory_store.pop(key, None)
            else:
                self._memory_store.clear()
        redis_client = RedisClient.get_client()
        if redis_client:
            try:
                if key:
                    redis_client.delete(f"ratelimit:{key}")
            except Exception:
                pass


rate_limiter = SlidingWindowRateLimiter()
