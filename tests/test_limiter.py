import time
import pytest
import asyncio
from app.limiter import check_sliding_window
from app.redis_client import redis_db

@pytest.fixture(autouse=True)
async def setup_teardown():
    # Clean up test keys before each test
    keys = await redis_db.keys("rate_limit:test:*")
    for key in keys:
        await redis_db.delete(key)
    yield
    # Clean up after
    keys = await redis_db.keys("rate_limit:test:*")
    for key in keys:
        await redis_db.delete(key)

@pytest.mark.asyncio
async def test_sliding_window_allows_under_limit():
    key = "rate_limit:test:ip1"
    
    # Allow 3 requests in 10 seconds
    for _ in range(3):
        allowed = await check_sliding_window(key, limit=3, window_seconds=10)
        assert allowed is True

@pytest.mark.asyncio
async def test_sliding_window_blocks_over_limit():
    key = "rate_limit:test:ip2"
    
    # Make 3 allowed requests
    for _ in range(3):
        await check_sliding_window(key, limit=3, window_seconds=10)
        
    # 4th request should be blocked
    allowed = await check_sliding_window(key, limit=3, window_seconds=10)
    assert allowed is False

@pytest.mark.asyncio
async def test_sliding_window_expires_old_requests():
    key = "rate_limit:test:ip3"
    
    # 1 allowed request, window is 1 second
    allowed = await check_sliding_window(key, limit=1, window_seconds=1)
    assert allowed is True
    
    # Next immediate request blocked
    allowed = await check_sliding_window(key, limit=1, window_seconds=1)
    assert allowed is False
    
    # Wait for 1.1 seconds so the window passes
    await asyncio.sleep(1.1)
    
    # Now it should be allowed again
    allowed = await check_sliding_window(key, limit=1, window_seconds=1)
    assert allowed is True
