from fastapi import FastAPI, Request, HTTPException, Depends, Header, status, WebSocket, WebSocketDisconnect, BackgroundTasks
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from typing import Optional
from pydantic import BaseModel
import json
import hashlib
import time
import asyncio

from prometheus_client import make_asgi_app, Counter, Histogram
from app.config import settings
from app.redis_client import redis_db
from app.limiter import check_sliding_window
from app.api_keys import generate_api_key, validate_api_key, revoke_api_key, get_plan_limit
from app.shield import is_blocked, check_burst_protection, record_violation, unblock_ip, record_suspicious_404, check_anomaly
from app.metrics import record_metric, get_dashboard_metrics, log_security_event
from app.ml import ml_background_task

# Prometheus Metrics
REQUEST_COUNT = Counter('app_request_count', 'Total requests', ['method', 'endpoint', 'http_status'])
REQUEST_LATENCY = Histogram('app_request_latency_seconds', 'Request latency', ['endpoint'])

app = FastAPI(title="AI Rate Limiter + API Shield V2")

# Add Prometheus metrics endpoint
metrics_app = make_asgi_app()
app.mount("/metrics", metrics_app)

# Add CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup_event():
    # Verify Redis connection on startup
    try:
        await asyncio.wait_for(redis_db.ping(), timeout=2.0)
        print("✅ Redis connection established successfully.")
    except Exception:
        print("\n" + "=" * 70)
        print(f"⚠️  NOTICE: Redis instance at {settings.REDIS_HOST}:{settings.REDIS_PORT} is not reachable.")
        print("   Rate limiting, blocking, and ML telemetry require an active Redis service.")
        print("   Start Redis with Docker:   docker compose up -d redis")
        print("=" * 70 + "\n")
    # Start ML background task
    asyncio.create_task(ml_background_task())

# --- Models ---
class KeyGenRequest(BaseModel):
    owner: str
    plan: str

# --- Middleware ---

@app.middleware("http")
async def security_shield_middleware(request: Request, call_next):
    start_time = time.time()
    client_ip = request.client.host
    path = request.url.path
    
    # 0. Generate Device Fingerprint
    user_agent = request.headers.get("user-agent", "")
    accept_lang = request.headers.get("accept-language", "")
    fp_string = f"{client_ip}|{user_agent}|{accept_lang}"
    fingerprint = hashlib.sha256(fp_string.encode()).hexdigest()[:16]
    
    # Skip shield for docs and metrics
    if path in ["/docs", "/openapi.json", "/metrics"]:
        response = await call_next(request)
        REQUEST_COUNT.labels(request.method, path, response.status_code).inc()
        REQUEST_LATENCY.labels(path).observe(time.time() - start_time)
        return response
        
    # 1. Check IP and Fingerprint Blocklist
    if await is_blocked(client_ip, "ip") or await is_blocked(fingerprint, "fingerprint"):
        await record_metric(path, 403, blocked=True)
        REQUEST_COUNT.labels(request.method, path, 403).inc()
        return JSONResponse(
            status_code=403, 
            content={"detail": "Your IP/Device has been temporarily blocked due to abusive behavior."}
        )
        
    # 2. ML Anomaly Detection Check
    is_normal = await check_anomaly(client_ip, fingerprint)
    if not is_normal:
        await record_metric(path, 403, blocked=True)
        REQUEST_COUNT.labels(request.method, path, 403).inc()
        return JSONResponse(status_code=403, content={"detail": "Anomaly detected. Access denied."})

    # 3. Check Burst Protection (5 seconds sliding window)
    if not await check_burst_protection(client_ip):
        await record_metric(path, 429, blocked=True)
        REQUEST_COUNT.labels(request.method, path, 429).inc()
        return JSONResponse(
            status_code=429, 
            content={"detail": "Burst rate limit exceeded. You have been temporarily blocked."}
        )
        
    # 4. Global per-IP Rate Limiting (60 seconds)
    api_key_header = request.headers.get("X-API-Key")
    
    if not api_key_header:
        ip_limit_key = f"rate_limit:ip:global:{client_ip}"
        if not await check_sliding_window(ip_limit_key, limit=settings.GLOBAL_RATE_LIMIT, window_seconds=settings.GLOBAL_RATE_WINDOW):
            await record_violation(client_ip, "Global IP rate limit exceeded", block_type="ip")
            await record_violation(fingerprint, "Global IP rate limit exceeded", block_type="fingerprint")
            await record_metric(path, 429, blocked=True)
            REQUEST_COUNT.labels(request.method, path, 429).inc()
            return JSONResponse(
                status_code=429, 
                content={"detail": "Too many requests. Please use an API key for higher limits."}
            )

    # Process Request
    response = await call_next(request)
    
    # 5. Suspicious behavior detection (404 tracking)
    if response.status_code == 404:
        await record_suspicious_404(client_ip, path)
        
    # Record success metric if not blocked
    if response.status_code != 429 and response.status_code != 403:
        await record_metric(path, response.status_code, blocked=False)
        
    # Prometheus Metrics
    REQUEST_COUNT.labels(request.method, path, response.status_code).inc()
    REQUEST_LATENCY.labels(path).observe(time.time() - start_time)
        
    return response

# --- Dependencies ---

def verify_admin_token(x_admin_token: str = Header(...)):
    if x_admin_token != settings.ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid admin token")
    return True

async def verify_api_key(request: Request, x_api_key: str = Header(...)):
    key_data = await validate_api_key(x_api_key)
    if not key_data:
        raise HTTPException(status_code=401, detail="Invalid or revoked API Key")
        
    # Apply Per-API Key Rate Limiting
    plan = key_data["plan"]
    limit = get_plan_limit(plan)
    
    # Sliding window for this API key
    limiter_key = f"rate_limit:apikey:{x_api_key}"
    if not await check_sliding_window(limiter_key, limit, window_seconds=60):
        client_ip = request.client.host
        await record_violation(client_ip, f"API Key ({plan}) rate limit exceeded", block_type="ip")
        raise HTTPException(status_code=429, detail=f"Rate limit exceeded for {plan} plan ({limit} req/min).")
        
    return key_data

# --- Endpoints ---

@app.get("/")
async def root():
    return {"message": "Welcome to AI Rate Limiter + API Shield V2"}

@app.get("/public")
async def public_endpoint():
    """A public endpoint with standard per-IP rate limiting."""
    return {"message": f"This is a public endpoint. Max {settings.GLOBAL_RATE_LIMIT} requests per {settings.GLOBAL_RATE_WINDOW} seconds per IP."}

@app.post("/login")
async def login(request: Request):
    """Simulated login to test suspicious behavior detection."""
    client_ip = request.client.host
    key = f"rate_limit:login:{client_ip}"
    if not await check_sliding_window(key, limit=5, window_seconds=60):
        await record_violation(client_ip, "Too many login attempts", block_type="ip")
        raise HTTPException(status_code=429, detail="Too many login attempts")
        
    return {"message": "Login attempt processed"}

@app.get("/protected")
async def protected_endpoint(api_key_data: dict = Depends(verify_api_key)):
    """A protected endpoint that requires a valid API key."""
    return {
        "message": "Access granted to protected endpoint.",
        "plan": api_key_data["plan"],
        "owner": api_key_data["owner"]
    }

# --- Admin Endpoints ---

@app.post("/generate-key", dependencies=[Depends(verify_admin_token)])
async def create_api_key(req: KeyGenRequest):
    api_key = await generate_api_key(req.owner, req.plan)
    if not api_key:
        raise HTTPException(status_code=400, detail="Invalid plan. Choose 'free', 'pro', or 'enterprise'.")
    return {"api_key": api_key, "plan": req.plan, "owner": req.owner}

@app.post("/revoke-key", dependencies=[Depends(verify_admin_token)])
async def revoke_key(api_key: str = Header(...)):
    success = await revoke_api_key(api_key)
    if not success:
        raise HTTPException(status_code=404, detail="API key not found")
    return {"message": "API Key revoked successfully."}

@app.get("/admin/stats", dependencies=[Depends(verify_admin_token)])
async def get_stats():
    return await get_dashboard_metrics()

@app.get("/admin/blocked", dependencies=[Depends(verify_admin_token)])
async def get_blocked_ips():
    keys = await redis_db.keys("blocked:*")
    blocked = []
    for key in keys:
        parts = key.split(":")
        block_type = parts[1]
        identifier = parts[2]
        reason = await redis_db.get(key)
        ttl = await redis_db.ttl(key)
        blocked.append({"type": block_type, "identifier": identifier, "reason": reason, "expires_in_seconds": ttl})
    return {"blocked": blocked}

@app.post("/admin/unblock/{ip}", dependencies=[Depends(verify_admin_token)])
async def unblock_ip_endpoint(ip: str):
    if await unblock_ip(ip):
        return {"message": f"IP {ip} unblocked successfully."}
    raise HTTPException(status_code=404, detail="IP not found in blocklist.")
    
@app.get("/admin/logs", dependencies=[Depends(verify_admin_token)])
async def get_logs(limit: int = 50):
    logs_raw = await redis_db.lrange("security:logs", 0, limit - 1)
    logs = [json.loads(log) for log in logs_raw]
    return {"logs": logs}

# --- WebSocket Live Dashboard ---

@app.websocket("/admin/ws")
async def websocket_endpoint(websocket: WebSocket, token: Optional[str] = None):
    """
    Live stream of security events using Redis Pub/Sub.
    """
    await websocket.accept()
    
    # Simple query param token check for WebSockets
    if token != settings.ADMIN_TOKEN:
        await websocket.send_text('{"error": "Unauthorized"}')
        await websocket.close()
        return
        
    pubsub = redis_db.pubsub()
    await pubsub.subscribe("security:events")
    
    try:
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if message:
                await websocket.send_text(message['data'])
            # Provide a non-blocking yield
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        await pubsub.unsubscribe("security:events")
