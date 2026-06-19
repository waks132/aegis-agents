from __future__ import annotations

from app.core.config import settings


def _build_redis():
    """Return an async Redis client.

    - ``memory://``  -> in-process fakeredis (no server, used for dev & tests)
    - anything else  -> real redis.asyncio client (docker-compose / prod)
    """
    url = settings.REDIS_URL
    if url.startswith("memory://"):
        import fakeredis.aioredis as fakeredis

        return fakeredis.FakeRedis(decode_responses=True)

    from redis.asyncio import Redis

    return Redis.from_url(url, decode_responses=True)


redis_client = _build_redis()
