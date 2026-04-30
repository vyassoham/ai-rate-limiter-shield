import redis.asyncio as redis
from app.config import settings

def get_redis_client() -> redis.Redis:
    """
    Creates and returns an async Redis client instance.
    Uses environment variables for configuration.
    """
    # Connection pool helps manage connections efficiently
    pool = redis.ConnectionPool(
        host=settings.REDIS_HOST,
        port=settings.REDIS_PORT,
        db=settings.REDIS_DB,
        password=settings.REDIS_PASSWORD,
        decode_responses=True # Returns strings instead of bytes
    )
    return redis.Redis(connection_pool=pool)

# Global async redis client
redis_db = get_redis_client()
