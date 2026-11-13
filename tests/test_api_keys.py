import pytest
from app.api_keys import generate_api_key, validate_api_key, revoke_api_key
from app.redis_client import redis_db

@pytest.fixture(autouse=True)
async def setup_teardown():
    # Setup
    yield
    # We could clean up apikeys but since they are random, we just let them be or delete them.

@pytest.mark.asyncio
async def test_generate_api_key_valid_plan():
    api_key = await generate_api_key("test_owner", "pro")
    
    assert api_key is not None
    assert api_key.startswith("sk_")
    is_member = await redis_db.sismember("apikeys:active", api_key)
    assert bool(is_member) is True

@pytest.mark.asyncio
async def test_generate_api_key_invalid_plan():
    api_key = await generate_api_key("test_owner", "invalid_plan")
    assert api_key is None

@pytest.mark.asyncio
async def test_validate_existing_key():
    api_key = await generate_api_key("test_owner_2", "free")
    
    data = await validate_api_key(api_key)
    assert data is not None
    assert data["owner"] == "test_owner_2"
    assert data["plan"] == "free"
    assert data["status"] == "active"

@pytest.mark.asyncio
async def test_validate_invalid_key():
    data = await validate_api_key("sk_invalid123")
    assert data is None

@pytest.mark.asyncio
async def test_revoke_key():
    api_key = await generate_api_key("test_owner_3", "enterprise")
    
    # Revoke
    success = await revoke_api_key(api_key)
    assert success is True
    
    # Validate should fail now
    data = await validate_api_key(api_key)
    assert data is None
    
    # Should not be in active set
    is_member = await redis_db.sismember("apikeys:active", api_key)
    assert bool(is_member) is False
