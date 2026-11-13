import os
import sys
import pytest
import fakeredis.aioredis as fake_async_redis

# Ensure repository root is on sys.path for test execution
root_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)

# Create a shared in-memory fake redis client for isolated unit tests
_fake_client = fake_async_redis.FakeRedis(decode_responses=True)

async def _fake_eval(script, numkeys, *keys_and_args):
    """Simulate atomic sliding window Lua script using native Redis ZSET operations in fakeredis."""
    key = keys_and_args[0]
    window_start = float(keys_and_args[1])
    window_seconds = int(keys_and_args[2])
    limit = int(keys_and_args[3])
    current_time = float(keys_and_args[4])
    request_id = str(keys_and_args[5])
    
    await _fake_client.zremrangebyscore(key, 0, window_start)
    current_count = await _fake_client.zcard(key)
    if current_count < limit:
        await _fake_client.zadd(key, {request_id: current_time})
        await _fake_client.expire(key, window_seconds)
        return 1
    return 0

_fake_client.eval = _fake_eval

# Patch app.redis_client.redis_db globally
import app.redis_client
app.redis_client.redis_db = _fake_client

import app.api_keys
import app.limiter
import app.shield
import app.metrics
app.api_keys.redis_db = _fake_client
app.limiter.redis_db = _fake_client
app.shield.redis_db = _fake_client
app.metrics.redis_db = _fake_client

@pytest.fixture(autouse=True)
def mock_redis_fixtures(monkeypatch):
    """Ensure all test modules use the fake in-memory Redis client."""
    from app import redis_client
    monkeypatch.setattr(redis_client, "redis_db", _fake_client)
    
    try:
        import tests.test_api_keys
        monkeypatch.setattr(tests.test_api_keys, "redis_db", _fake_client)
    except (ImportError, AttributeError):
        pass

    try:
        import tests.test_limiter
        monkeypatch.setattr(tests.test_limiter, "redis_db", _fake_client)
    except (ImportError, AttributeError):
        pass
