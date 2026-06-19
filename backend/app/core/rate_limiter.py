from __future__ import annotations

import time

from redis.asyncio import Redis

# Token-bucket rate limiter (distributed, atomic via Lua).
# Smooth traffic shaping with no burst at window reset; Redis-Cluster compatible.

_LUA_SCRIPT = """
local key = KEYS[1]
local max_tokens = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local cost = tonumber(ARGV[4])

local bucket = redis.call('HMGET', key, 'tokens', 'last_refill')
local tokens = tonumber(bucket[1]) or max_tokens
local last_refill = tonumber(bucket[2]) or now

local elapsed = now - last_refill
tokens = math.min(max_tokens, tokens + elapsed * refill_rate)

if tokens >= cost then
    tokens = tokens - cost
    redis.call('HMSET', key, 'tokens', tokens, 'last_refill', now)
    redis.call('EXPIRE', key, 3600)
    return 1
else
    redis.call('HMSET', key, 'tokens', tokens, 'last_refill', now)
    redis.call('EXPIRE', key, 3600)
    return 0
end
"""


class RateLimiter:
    def __init__(self, redis: Redis):
        self.redis = redis

    async def check(
        self,
        key: str,
        max_requests: int,
        window_seconds: int,
        burst: int | None = None,
    ) -> bool:
        """Return True if the request is allowed, False if the limit is exceeded."""
        burst = burst or max_requests
        refill_rate = max_requests / window_seconds
        result = await self.redis.eval(_LUA_SCRIPT, 1, key, burst, refill_rate, time.time(), 1)
        return int(result) == 1

    async def get_remaining(self, key: str, max_requests: int, window_seconds: int) -> dict:
        bucket = await self.redis.hmget(key, "tokens", "last_refill")
        if not bucket[0]:
            return {"remaining": max_requests, "reset": window_seconds}
        tokens = float(bucket[0])
        last_refill = float(bucket[1])
        now = time.time()
        refill_rate = max_requests / window_seconds
        tokens = min(max_requests, tokens + (now - last_refill) * refill_rate)
        return {"remaining": max(0, int(tokens)), "reset": int(window_seconds - (now - last_refill))}
