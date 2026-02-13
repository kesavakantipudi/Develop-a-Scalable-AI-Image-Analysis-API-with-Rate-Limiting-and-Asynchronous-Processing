"""
Configuration management for the Image Analysis API.
Loads settings from environment variables.
"""
from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # Redis Configuration
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_URL: Optional[str] = None
    
    # Rate Limiting Configuration
    RATE_LIMIT_INTERVAL_SECONDS: int = 60
    RATE_LIMIT_MAX_REQUESTS: int = 5
    
    # Caching Configuration
    CACHE_TTL_SECONDS: int = 3600
    
    # Application Configuration
    APP_NAME: str = "AI Image Analysis API"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False
    
    # RQ Configuration
    RQ_QUEUE_NAME: str = "default"
    
    # Model Configuration
    MODEL_NAME: str = "mobilenet"  # Options: mobilenet, resnet50
    MODEL_CACHE_DIR: str = "./model_cache"
    
    # Image Processing Configuration
    MAX_IMAGE_SIZE_MB: int = 10
    ALLOWED_IMAGE_FORMATS: list = ["JPEG", "PNG", "JPG", "WEBP"]
    
    class Config:
        env_file = ".env"
        case_sensitive = True
    
    @property
    def redis_url_computed(self) -> str:
        """Compute Redis URL if not explicitly provided."""
        if self.REDIS_URL:
            return self.REDIS_URL
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/{self.REDIS_DB}"


# Global settings instance
settings = Settings()
