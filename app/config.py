from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # Redis configuration
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: str = ""
    
    # App configuration
    ADMIN_TOKEN: str = "super-secret-admin-token-123"
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    
    # Shield configuration
    GLOBAL_RATE_LIMIT: int = 10
    GLOBAL_RATE_WINDOW: int = 60
    BURST_LIMIT: int = 20
    BURST_WINDOW: int = 5
    VIOLATION_LIMIT: int = 3
    BLOCK_DURATION: int = 600
    
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
