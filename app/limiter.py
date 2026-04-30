import time
import uuid
from app.redis_client import redis_db

# Lua script for atomic sliding window rate limiting
# Reduces 3 network trips to 1 atomic operation
SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local window_start = tonumber(ARGV[1])
local window_seconds = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local current_time = tonumber(ARGV[4])
local request_id = ARGV[5]

-- 1. Remove elements older than the window start
redis.call('ZREMRANGEBYSCORE', key, 0, window_start)

-- 2. Count elements in the current window
local current_count = tonumber(redis.call('ZCARD', key))

-- 3. Check if limit is exceeded
if current_count < limit then
    -- Add the current request with its timestamp as the score
    redis.call('ZADD', key, current_time, request_id)
    -- Set TTL on the key to clean it up automatically
    redis.call('EXPIRE', key, window_seconds)
    return 1 -- Allowed
else
    return 0 -- Rate limited
end
"""

async def check_sliding_window(key: str, limit: int, window_seconds: int = 60) -> bool:
    """
    Implements a Sliding Window rate limiter using a Redis Lua Script for atomicity.
    
    - key: Redis key to identify the caller (e.g., rate_limit:ip:127.0.0.1)
    - limit: Max requests allowed in the window
    - window_seconds: Duration of the window
    
    Returns: True if request is allowed, False if limit exceeded.
    """
    current_time = time.time()
    window_start = current_time - window_seconds
    request_id = str(uuid.uuid4())
    
    # eval(script, numkeys, *keys_and_args)
    result = await redis_db.eval(
        SLIDING_WINDOW_LUA, 
        1, 
        key, 
        window_start, 
        window_seconds, 
        limit, 
        current_time, 
        request_id
    )
    
    return bool(result)
