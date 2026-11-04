import logging
import time

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


class RuntimeState:
    def __init__(
        self,
        redis_url: str | None,
        failure_threshold: int,
        cooldown_seconds: int,
    ) -> None:
        self._redis = Redis.from_url(redis_url, decode_responses=True) if redis_url else None
        self._failure_threshold = failure_threshold
        self._cooldown_seconds = cooldown_seconds
        self._local_failures: dict[str, tuple[int, float]] = {}
        self._local_open_until: dict[str, float] = {}

    async def is_open(self, model_id: str) -> bool:
        if self._redis is None:
            return self._is_locally_open(model_id)
        try:
            return bool(await self._redis.exists(f"router:circuit:{model_id}"))
        except RedisError:
            logger.exception("Redis circuit-breaker lookup failed for %s", model_id)
            return self._is_locally_open(model_id)

    async def record_failure(self, model_id: str) -> None:
        now = time.monotonic()
        count, expires_at = self._local_failures.get(model_id, (0, now))
        if now >= expires_at:
            count = 0
        count += 1
        self._local_failures[model_id] = (
            count,
            now + self._cooldown_seconds,
        )
        if count >= self._failure_threshold:
            self._local_open_until[model_id] = now + self._cooldown_seconds
        if self._redis is None:
            return
        try:
            failures = await self._redis.incr(f"router:failures:{model_id}")
            if failures == 1:
                await self._redis.expire(
                    f"router:failures:{model_id}", self._cooldown_seconds
                )
            if failures >= self._failure_threshold:
                await self._redis.set(
                    f"router:circuit:{model_id}",
                    "open",
                    ex=self._cooldown_seconds,
                )
        except RedisError:
            logger.exception("Redis circuit-breaker update failed for %s", model_id)

    async def record_success(self, model_id: str) -> None:
        self._local_failures.pop(model_id, None)
        self._local_open_until.pop(model_id, None)
        if self._redis is None:
            return
        try:
            await self._redis.delete(
                f"router:failures:{model_id}", f"router:circuit:{model_id}"
            )
        except RedisError:
            logger.exception("Redis circuit-breaker reset failed for %s", model_id)

    def _is_locally_open(self, model_id: str) -> bool:
        now = time.monotonic()
        open_until = self._local_open_until.get(model_id, 0)
        if now < open_until:
            return True
        self._local_open_until.pop(model_id, None)
        return False

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
