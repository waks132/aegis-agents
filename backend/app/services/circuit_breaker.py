from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from redis.asyncio import Redis


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


FAILURE_LUA = """
local failures_key = KEYS[1]
local state_key = KEYS[2]
local threshold = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])
local failures = redis.call('INCR', failures_key)
redis.call('EXPIRE', failures_key, ttl)
if failures >= threshold then
  redis.call('SETEX', state_key, ttl, 'open')
end
return failures
"""


@dataclass(slots=True)
class CircuitBreakerConfig:
    failure_threshold: int = 3
    open_ttl_seconds: int = 30
    failure_counter_ttl_seconds: int = 60


class RedisCircuitBreaker:
    def __init__(self, redis: Redis, name: str, config: CircuitBreakerConfig | None = None):
        self.redis = redis
        self.name = name
        self.config = config or CircuitBreakerConfig()

    @property
    def state_key(self) -> str:
        return f"cb:{self.name}:state"

    @property
    def failures_key(self) -> str:
        return f"cb:{self.name}:failures"

    async def state(self) -> CircuitState:
        state = await self.redis.get(self.state_key)
        return CircuitState(state) if state else CircuitState.CLOSED

    async def allow_request(self) -> bool:
        state = await self.state()
        return state in {CircuitState.CLOSED, CircuitState.HALF_OPEN}

    async def record_failure(self) -> None:
        await self.redis.eval(
            FAILURE_LUA,
            2,
            self.failures_key,
            self.state_key,
            self.config.failure_threshold,
            self.config.open_ttl_seconds,
        )

    async def record_success(self) -> None:
        pipe = self.redis.pipeline()
        pipe.delete(self.failures_key)
        pipe.set(self.state_key, CircuitState.CLOSED.value, ex=self.config.failure_counter_ttl_seconds)
        await pipe.execute()
