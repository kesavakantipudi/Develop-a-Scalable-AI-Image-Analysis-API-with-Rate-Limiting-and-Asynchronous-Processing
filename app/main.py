"""
FastAPI application entry point and API routes.
"""
from fastapi import FastAPI, HTTPException, Depends, status, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import uuid
from typing import Dict, Any

from app.core.config import settings
from app.core.utils import logger
from app.models import (
    AnalyzeImageRequest,
    AnalyzeImageResponse,
    JobStatusResponse,
    JobStatus,
    ErrorResponse,
    HealthResponse,
    AnalysisResult
)
from app.services import load_image_from_request, get_image_hash_from_bytes
from app.tasks import (
    enqueue_analysis_job,
    get_job_status,
    get_cached_result,
    set_job_status
)
from app.dependencies import rate_limit_check, check_redis_health


# Initialize FastAPI app
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="High-performance API for asynchronous AI-powered image analysis with rate limiting and caching",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify allowed origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup_event():
    """Initialize application on startup."""
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION}")
    logger.info(f"Redis URL: {settings.redis_url_computed}")
    logger.info(f"Rate limit: {settings.RATE_LIMIT_MAX_REQUESTS} requests per {settings.RATE_LIMIT_INTERVAL_SECONDS}s")
    logger.info(f"Cache TTL: {settings.CACHE_TTL_SECONDS}s")
    
    # Check Redis connection
    redis_healthy = await check_redis_health()
    if not redis_healthy:
        logger.warning("Redis connection could not be established at startup")
    else:
        logger.info("Redis connection established successfully")


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on application shutdown."""
    logger.info("Shutting down application")


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Custom HTTP exception handler."""
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
        headers=exc.headers
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    """Handle unexpected exceptions."""
    logger.error(f"Unhandled exception: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "An internal server error occurred"}
    )


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["Health"],
    summary="Health check endpoint"
)
async def health_check():
    """
    Check the health status of the API and its dependencies.
    
    Returns:
        Health status including Redis connection state
    """
    redis_healthy = await check_redis_health()
    
    return HealthResponse(
        status="healthy" if redis_healthy else "degraded",
        redis_connected=redis_healthy
    )


@app.post(
    "/analyze-image",
    response_model=AnalyzeImageResponse,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["Image Analysis"],
    summary="Submit an image for asynchronous analysis",
    responses={
        202: {"description": "Image accepted for processing"},
        400: {"model": ErrorResponse, "description": "Invalid request"},
        429: {"model": ErrorResponse, "description": "Rate limit exceeded"}
    },
    dependencies=[Depends(rate_limit_check)]
)
async def analyze_image(request: AnalyzeImageRequest):
    """
    Submit an image for asynchronous analysis.
    
    The image will be queued for processing and a job ID will be returned immediately.
    Use the job ID to check the analysis status and retrieve results.
    
    **Rate Limiting:** This endpoint is rate-limited to prevent abuse.
    
    **Caching:** If an identical image has been analyzed recently, the cached result
    may be returned faster.
    
    Args:
        request: Image data (either base64 encoded or URL)
    
    Returns:
        Job ID and initial status (PENDING)
    
    Raises:
        HTTPException: 400 for invalid image data, 429 for rate limit exceeded
    """
    try:
        # Load and validate image
        logger.info("Processing image analysis request")
        image, image_bytes = load_image_from_request(
            request.image_data,
            request.image_url
        )
        
        # Generate image hash for caching
        image_hash = get_image_hash_from_bytes(image_bytes)
        logger.info(f"Image hash: {image_hash}")
        
        # Check if result is already cached
        cached_result = get_cached_result(image_hash)
        if cached_result:
            logger.info("Cache hit! Returning cached result immediately")
            # Generate a job ID for consistency
            job_id = str(uuid.uuid4())
            
            # Store job with cached result
            set_job_status(
                job_id,
                JobStatus.COMPLETED,
                result=cached_result
            )
            
            return AnalyzeImageResponse(
                job_id=job_id,
                status=JobStatus.COMPLETED
            )
        
        # Generate unique job ID
        job_id = str(uuid.uuid4())
        logger.info(f"Generated job ID: {job_id}")
        
        # Enqueue analysis job
        await enqueue_analysis_job(job_id, image_bytes, image_hash)
        
        return AnalyzeImageResponse(
            job_id=job_id,
            status=JobStatus.PENDING
        )
    
    except ValueError as e:
        logger.error(f"Validation error: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except Exception as e:
        logger.error(f"Error processing request: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to process image analysis request"
        )


@app.get(
    "/analysis-status/{job_id}",
    response_model=JobStatusResponse,
    tags=["Image Analysis"],
    summary="Get the status of an analysis job",
    responses={
        200: {"description": "Job status retrieved successfully"},
        400: {"model": ErrorResponse, "description": "Invalid job ID format"},
        404: {"model": ErrorResponse, "description": "Job not found"}
    }
)
async def get_analysis_status(job_id: str):
    """
    Get the status and result of an image analysis job.
    
    **Job Statuses:**
    - `PENDING`: Job is queued and waiting to be processed
    - `PROCESSING`: Job is currently being processed
    - `COMPLETED`: Job completed successfully, result is available
    - `FAILED`: Job failed, error message is available
    
    Args:
        job_id: Unique job identifier returned from /analyze-image
    
    Returns:
        Job status and result (if completed)
    
    Raises:
        HTTPException: 400 for invalid job ID, 404 if job not found
    """
    try:
        # Validate job ID format (UUID)
        try:
            uuid.UUID(job_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid job ID format. Must be a valid UUID."
            )
        
        # Get job status
        job_data = get_job_status(job_id)
        
        # Build response
        response_data = {
            "job_id": job_data["job_id"],
            "status": JobStatus(job_data["status"])
        }
        
        # Add result if completed
        if "result" in job_data:
            response_data["result"] = AnalysisResult(**job_data["result"])
            response_data["cached"] = job_data.get("cached", False)
        
        # Add error if failed
        if "error" in job_data:
            response_data["error"] = job_data["error"]
        
        return JobStatusResponse(**response_data)
    
    except ValueError as e:
        error_msg = str(e)
        if "not found" in error_msg.lower():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=error_msg
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error_msg
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error retrieving job status: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve job status"
        )


@app.get(
    "/",
    tags=["Root"],
    summary="API root endpoint"
)
async def root():
    """
    Root endpoint providing API information.
    
    Returns:
        API information and documentation links
    """
    return {
        "name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "description": "High-performance API for asynchronous AI-powered image analysis",
        "documentation": {
            "swagger": "/docs",
            "redoc": "/redoc"
        },
        "endpoints": {
            "health": "/health",
            "analyze_image": "/analyze-image",
            "analysis_status": "/analysis-status/{job_id}"
        }
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG
    )
