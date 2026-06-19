from __future__ import annotations

from redis.asyncio import Redis


class TokenRevocationService:
    """Stores revoked JWT IDs (jti) in Redis with a TTL matching token lifetime."""

    def __init__(self, redis: Redis, prefix: str = "revoked_jti"):
        self.redis = redis
        self.prefix = prefix

    def _key(self, jti: str) -> str:
        return f"{self.prefix}:{jti}"

    async def revoke(self, *, jti: str, ttl_seconds: int) -> None:
        await self.redis.set(self._key(jti), "1", ex=ttl_seconds)

    async def is_revoked(self, jti: str) -> bool:
        return bool(await self.redis.exists(self._key(jti)))
