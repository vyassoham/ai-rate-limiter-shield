import uuid
import time
from typing import Optional, Dict
from app.redis_client import redis_db

# Available plans and their limits (requests per minute)
PLANS = {
    "free": 20,
    "pro": 100,
    "enterprise": 1000
}

async def generate_api_key(owner: str, plan: str) -> Optional[str]:
    """
    Generates a new API key, stores it in a Redis Hash, 
    and adds it to the active keys set.
    """
    if plan not in PLANS:
        return None
        
    api_key = f"sk_{uuid.uuid4().hex}"
    
    key_data = {
        "owner": owner,
        "plan": plan,
        "status": "active",
        "created_at": str(int(time.time()))
    }
    
    # Store key metadata in a Hash
    await redis_db.hset(f"apikey:{api_key}", mapping=key_data)
    
    # Add to the set of active keys
    await redis_db.sadd("apikeys:active", api_key)
    
    # Update metrics
    await redis_db.hincrby("metrics:apikeys", "total_created", 1)
    
    return api_key

async def validate_api_key(api_key: str) -> Optional[Dict[str, str]]:
    """
    Validates an API key and returns its metadata.
    """
    if not api_key:
        return None
        
    # Check if key exists and get all hash fields
    key_data = await redis_db.hgetall(f"apikey:{api_key}")
    
    if not key_data:
        return None
        
    if key_data.get("status") != "active":
        return None
        
    return key_data

async def revoke_api_key(api_key: str) -> bool:
    """
    Revokes an API key by updating its status and removing it from active set.
    """
    if not await redis_db.exists(f"apikey:{api_key}"):
        return False
        
    # Update status in the Hash
    await redis_db.hset(f"apikey:{api_key}", "status", "revoked")
    
    # Remove from active keys set
    await redis_db.srem("apikeys:active", api_key)
    
    return True

def get_plan_limit(plan: str) -> int:
    """Returns the requests per minute limit for a given plan."""
    return PLANS.get(plan, 0)
