import time
import json
from app.redis_client import redis_db

async def log_security_event(event_type: str, ip: str, reason: str, metadata: dict = None):
    """
    Logs a security event to a Redis List (capped at 1000 items) and publishes to Pub/Sub.
    """
    log_entry = {
        "timestamp": time.time(),
        "event_type": event_type,
        "ip": ip,
        "reason": reason,
        "metadata": metadata or {}
    }
    log_str = json.dumps(log_entry)
    
    # Push to list and trim to keep only the last 1000 entries
    pipeline = redis_db.pipeline()
    pipeline.lpush("security:logs", log_str)
    pipeline.ltrim("security:logs", 0, 999)
    await pipeline.execute()
    
    # Publish to Redis Pub/Sub for live WebSockets
    await redis_db.publish("security:events", log_str)

async def record_metric(endpoint: str, status_code: int = 200, blocked: bool = False):
    """
    Records usage metrics for the dashboard using simple Strings and Hashes.
    """
    pipeline = redis_db.pipeline()
    
    # Increment total requests
    pipeline.incr("metrics:total_requests")
    
    # Increment endpoint hit counter
    pipeline.hincrby("metrics:endpoints", endpoint, 1)
    
    # Increment blocked counter if applicable
    if blocked:
        pipeline.incr("metrics:blocked_requests")
        
    await pipeline.execute()

async def get_dashboard_metrics() -> dict:
    """
    Retrieves all dashboard metrics from Redis.
    """
    total = await redis_db.get("metrics:total_requests") or "0"
    blocked = await redis_db.get("metrics:blocked_requests") or "0"
    endpoints = await redis_db.hgetall("metrics:endpoints")
    active_keys = await redis_db.scard("apikeys:active")
    
    # Top abusive IPs (could be derived from violations)
    # We will get all violation keys and sort them
    violation_keys = await redis_db.keys("violations:ip:*")
    abusive_ips = {}
    for key in violation_keys:
        ip = key.split(":")[-1]
        count = await redis_db.get(key)
        abusive_ips[ip] = int(count) if count else 0
        
    # Sort by count descending
    top_abusive = dict(sorted(abusive_ips.items(), key=lambda item: item[1], reverse=True)[:10])
    
    return {
        "total_requests": int(total),
        "blocked_requests": int(blocked),
        "active_api_keys": active_keys,
        "requests_per_endpoint": {k: int(v) for k, v in endpoints.items()},
        "top_abusive_ips": top_abusive
    }
