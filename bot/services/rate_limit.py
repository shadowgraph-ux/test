import time
from collections import defaultdict, deque
class RateLimiter:
    def __init__(self, limit=10, redis_url=None):
        self.limit=limit; self.local=defaultdict(deque); self.redis=None
        if redis_url:
            try:
                from redis.asyncio import Redis
                self.redis=Redis.from_url(redis_url, decode_responses=True)
            except Exception: self.redis=None
    async def allowed(self, key):
        if self.redis:
            try:
                now=int(time.time()); bucket=f"anonrl:{key}:{now//60}"; count=await self.redis.incr(bucket)
                await self.redis.expire(bucket, 120); return count <= self.limit
            except Exception: pass
        now=time.monotonic(); q=self.local[key]
        while q and now-q[0] > 60: q.popleft()
        if len(q) >= self.limit: return False
        q.append(now); return True
