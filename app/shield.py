import time
from app.redis_client import redis_db
from app.metrics import log_security_event
from app.limiter import check_sliding_window
from app.config import settings
from app.ml import detector

# Configuration for shield
BURST_LIMIT = settings.BURST_LIMIT
BURST_WINDOW = settings.BURST_WINDOW
VIOLATION_LIMIT = settings.VIOLATION_LIMIT
BLOCK_DURATION = settings.BLOCK_DURATION

async def is_blocked(identifier: str, block_type: str = "ip") -> bool:
    """Checks if an IP or fingerprint is currently blocked."""
    return await redis_db.exists(f"blocked:{block_type}:{identifier}") == 1

async def block_identifier(identifier: str, reason: str, duration: int = BLOCK_DURATION, block_type: str = "ip"):
    """Adds an IP or fingerprint to the blocklist with a TTL."""
    await redis_db.setex(f"blocked:{block_type}:{identifier}", duration, reason)
    await log_security_event(f"{block_type}_blocked", identifier, reason, {"duration": duration})

async def unblock_ip(ip: str) -> bool:
    """Removes an IP from the blocklist."""
    if await redis_db.exists(f"blocked:ip:{ip}"):
        await redis_db.delete(f"blocked:ip:{ip}")
        await redis_db.delete(f"violations:ip:{ip}")
        await log_security_event("ip_unblocked", ip, "Manual unblock via admin")
        return True
    return False

async def record_violation(identifier: str, reason: str, block_type: str = "ip"):
    """
    Records a rate limit violation.
    If limit is exceeded, blocks the identifier.
    """
    violation_key = f"violations:{block_type}:{identifier}"
    
    # Increment violations, set TTL if it's the first one
    pipeline = redis_db.pipeline()
    pipeline.incr(violation_key)
    pipeline.expire(violation_key, 3600)
    results = await pipeline.execute()
    
    violations = results[0]
        
    if violations >= VIOLATION_LIMIT:
        await block_identifier(identifier, f"Repeated violations: {reason}", block_type=block_type)
        
    await log_security_event("rate_limit_violation", identifier, reason, {"current_violations": violations, "type": block_type})

async def check_burst_protection(ip: str) -> bool:
    """
    Detects if an IP is bursting too many requests in a short time.
    """
    key = f"rate_limit:burst:{ip}"
    allowed = await check_sliding_window(key, BURST_LIMIT, BURST_WINDOW)
    
    if not allowed:
        await block_identifier(ip, "Burst protection triggered", BLOCK_DURATION, block_type="ip")
        return False
    return True

async def record_suspicious_404(ip: str, path: str):
    """
    Tracks repeated 404 requests which might indicate directory traversal or fuzzing.
    """
    key = f"suspicious:404:{ip}"
    count = await redis_db.incr(key)
    if count == 1:
        await redis_db.expire(key, 60) # reset every minute
        
    if count > 10: # More than 10 404s in a minute
        await block_identifier(ip, "Suspicious behavior: Too many 404s")

async def check_anomaly(ip: str, fingerprint: str) -> bool:
    """
    Evaluates the request using the ML IsolationForest model.
    """
    # Gather basic features for the model
    # 1. Current hour
    hour = time.localtime().tm_hour
    
    # 2. Get current rate (rough estimate using burst key or global key)
    # For speed, we just check the ZCARD of the burst key
    rate_raw = await redis_db.zcard(f"rate_limit:burst:{ip}")
    req_rate = float(rate_raw or 0) * 12 # Extrapolate 5s window to 60s
    
    # 3. 404 ratio (404s / total reqs roughly)
    errs = await redis_db.get(f"suspicious:404:{ip}")
    err_count = float(errs or 0)
    err_ratio = (err_count / req_rate) if req_rate > 0 else 0.0
    
    # Predict
    score = detector.get_anomaly_score(hour, req_rate, err_ratio)
    
    # If strongly negative, it's highly anomalous
    if score < -0.15:
        await block_identifier(ip, f"ML Anomaly Detected (Score: {score:.2f})")
        await block_identifier(fingerprint, f"ML Anomaly Detected (Score: {score:.2f})", block_type="fingerprint")
        return False
        
    return True
