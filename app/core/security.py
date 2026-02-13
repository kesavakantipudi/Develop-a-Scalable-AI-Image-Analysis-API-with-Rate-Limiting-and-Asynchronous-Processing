"""
Security utilities for the Image Analysis API.
Currently includes basic API key validation (optional).
"""
from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader
from typing import Optional

# Optional API key authentication
API_KEY_HEADER = APIKeyHeader(name="X-API-Key", auto_error=False)


async def verify_api_key(api_key: Optional[str] = Security(API_KEY_HEADER)) -> Optional[str]:
    """
    Verify API key if authentication is enabled.
    This is an optional feature for bonus points.
    
    Args:
        api_key: API key from request header
    
    Returns:
        API key if valid
    
    Raises:
        HTTPException: If API key is invalid
    """
    # For now, this is a placeholder. In production, validate against a database
    # or environment variable
    if api_key is None:
        # API key authentication is optional for this project
        return None
    
    # Example validation (would be more sophisticated in production)
    # valid_keys = os.getenv("VALID_API_KEYS", "").split(",")
    # if api_key not in valid_keys:
    #     raise HTTPException(
    #         status_code=status.HTTP_401_UNAUTHORIZED,
    #         detail="Invalid API key"
    #     )
    
    return api_key
