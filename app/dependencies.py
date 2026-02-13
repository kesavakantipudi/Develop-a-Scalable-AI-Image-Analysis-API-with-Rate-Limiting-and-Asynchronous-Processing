"""
FastAPI dependencies for rate limiting, Redis connections, and other shared resources.
"""
import redis
import time
from fastapi import HTTPException, Request, status
from typing import Optional
from app.core.config import settings
from app.core.utils import logger


# Redis connection pool
redis_pool = redis.ConnectionPool.from_url(
    settings.redis_url_computed,
    max_connections=10,
    decode_responses=True
)


def get_redis_client() -> redis.Redis:
    """
    Get Redis client from connection pool.
    
    Returns:
        Redis client instance
    """
    return redis.Redis(connection_pool=redis_pool)


def get_client_ip(request: Request) -> str:
    """
    Extract client IP address from request.
    
    Args:
        request: FastAPI request object
    
    Returns:
        Client IP address
    """
    # Check for forwarded IP (in case of proxy/load balancer)
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    
    # Check for real IP header
    real_ip = request.headers.get("X-Real-IP")
    if real_ip:
        return real_ip
    
    # Fall back to direct client IP
    return request.client.host if request.client else "unknown"


async def rate_limit_check(request: Request) -> None:
    """
    Rate limiting dependency using sliding window counter algorithm.
    Implements a sliding window counter in Redis to track requests per client.
    
    Args:
        request: FastAPI request object
    
    Raises:
        HTTPException: 429 Too Many Requests if rate limit exceeded
    """
    client_ip = get_client_ip(request)
    redis_client = get_redis_client()
    
    try:
        current_time = int(time.time())
        window_start = current_time - settings.RATE_LIMIT_INTERVAL_SECONDS
        
        # Key for this client's rate limit tracking
        rate_limit_key = f"rate_limit:{client_ip}"
        
        # Use Redis sorted set for sliding window
        # Remove old entries outside the time window
        redis_client.zremrangebyscore(rate_limit_key, 0, window_start)
        
        # Count requests in current window
        request_count = redis_client.zcard(rate_limit_key)
        
        if request_count >= settings.RATE_LIMIT_MAX_REQUESTS:
            # Rate limit exceeded
            # Calculate retry-after time
            oldest_request = redis_client.zrange(rate_limit_key, 0, 0, withscores=True)
            if oldest_request:
                oldest_timestamp = int(oldest_request[0][1])
                retry_after = oldest_timestamp + settings.RATE_LIMIT_INTERVAL_SECONDS - current_time
            else:
                retry_after = settings.RATE_LIMIT_INTERVAL_SECONDS
            
            logger.warning(
                f"Rate limit exceeded for {client_ip}. "
                f"Count: {request_count}/{settings.RATE_LIMIT_MAX_REQUESTS}"
            )
            
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded. Maximum {settings.RATE_LIMIT_MAX_REQUESTS} "
                       f"requests per {settings.RATE_LIMIT_INTERVAL_SECONDS} seconds.",
                headers={"Retry-After": str(max(1, retry_after))}
            )
        
        # Add current request to the window
        redis_client.zadd(rate_limit_key, {str(current_time): current_time})
        
        # Set expiry on the key to prevent memory leak
        redis_client.expire(rate_limit_key, settings.RATE_LIMIT_INTERVAL_SECONDS + 10)
        
        logger.debug(
            f"Rate limit check passed for {client_ip}. "
            f"Count: {request_count + 1}/{settings.RATE_LIMIT_MAX_REQUESTS}"
        )
    
    except HTTPException:
        # Re-raise HTTP exceptions (rate limit exceeded)
        raise
    except Exception as e:
        logger.error(f"Error in rate limiting: {str(e)}")
        # On Redis failure, allow the request through (fail open)
        # In production, you might want to fail closed instead
        pass


async def check_redis_health() -> bool:
    """
    Check if Redis is available and responding.
    
    Returns:
        True if Redis is healthy, False otherwise
    """
    try:
        redis_client = get_redis_client()
        redis_client.ping()
        return True
    except Exception as e:
        logger.error(f"Redis health check failed: {str(e)}")
        return False
