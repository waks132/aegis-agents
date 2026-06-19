
# MODULE 2: Rate Limiter - Token Bucket Redis

rate_limiter_code = '''
# app/core/rate_limiter.py — Token Bucket avec Redis
# Usage: API rate limiting + bruteforce protection

import time
from typing import Optional
from redis.asyncio import Redis


class RateLimiter:
    """
    Rate limiter distribué basé sur token bucket.
    
    Avantages vs fixed window:
    - Pas de burst au reset de fenêtre
    - Smooth traffic shaping
    - Compatible Redis Cluster
    """
    
    def __init__(self, redis: Redis):
        self.redis = redis
    
    async def check(
        self, 
        key: str, 
        max_requests: int, 
        window_seconds: int,
        burst: Optional[int] = None
    ) -> bool:
        """
        Vérifie si la requête est autorisée.
        
        Args:
            key: Identifiant unique (ex: "login:192.168.1.1")
            max_requests: Nombre max de requêtes par fenêtre
            window_seconds: Taille de la fenêtre
            burst: Capacité burst (défaut = max_requests)
        
        Returns:
            True si autorisé, False si rate limit dépassé
        """
        burst = burst or max_requests
        
        # Lua script atomique pour éviter race conditions
        lua_script = """
            local key = KEYS[1]
            local max_tokens = tonumber(ARGV[1])
            local refill_rate = tonumber(ARGV[2])  -- tokens/sec
            local now = tonumber(ARGV[3])
            local cost = tonumber(ARGV[4])
            
            local bucket = redis.call('HMGET', key, 'tokens', 'last_refill')
            local tokens = tonumber(bucket[1]) or max_tokens
            local last_refill = tonumber(bucket[2]) or now
            
            -- Refill tokens
            local elapsed = now - last_refill
            tokens = math.min(max_tokens, tokens + elapsed * refill_rate)
            
            -- Check if request can be served
            if tokens >= cost then
                tokens = tokens - cost
                redis.call('HMSET', key, 'tokens', tokens, 'last_refill', now)
                redis.call('EXPIRE', key, 3600)  -- TTL 1h
                return 1
            else
                redis.call('HMSET', key, 'tokens', tokens, 'last_refill', now)
                redis.call('EXPIRE', key, 3600)
                return 0
            end
        """
        
        now = time.time()
        refill_rate = max_requests / window_seconds
        
        result = await self.redis.eval(
            lua_script,
            1,  # num keys
            key,
            burst,
            refill_rate,
            now,
            1  # cost per request
        )
        
        return result == 1
    
    async def get_remaining(self, key: str, max_requests: int, window_seconds: int) -> dict:
        """Retourne le nombre de requêtes restantes."""
        bucket = await self.redis.hmget(key, 'tokens', 'last_refill')
        if not bucket[0]:
            return {"remaining": max_requests, "reset": window_seconds}
        
        tokens = float(bucket[0])
        last_refill = float(bucket[1])
        now = time.time()
        refill_rate = max_requests / window_seconds
        
        tokens = min(max_requests, tokens + (now - last_refill) * refill_rate)
        
        return {
            "remaining": max(0, int(tokens)),
            "reset": int(window_seconds - (now - last_refill))
        }
'''

with open('/mnt/agents/output/rate_limiter.py', 'w') as f:
    f.write(rate_limiter_code)

print("✅ Rate Limiter sauvegardé: rate_limiter.py")
