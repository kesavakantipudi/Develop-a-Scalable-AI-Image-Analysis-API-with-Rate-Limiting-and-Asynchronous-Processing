"""
Redis Queue (RQ) background tasks for asynchronous image analysis.
"""
import redis
from rq import Queue
from typing import Dict, Any
from app.core.config import settings
from app.core.utils import logger, bytes_to_image
from app.services import classify_image, load_model
from app.models import JobStatus
import json


# Redis connection
redis_conn = redis.from_url(settings.redis_url_computed)

# RQ Queue instance
task_queue = Queue(settings.RQ_QUEUE_NAME, connection=redis_conn)


def analyze_image_task(job_id: str, image_bytes: bytes, image_hash: str) -> Dict[str, Any]:
    """
    Background task to analyze an image.
    This runs in the RQ worker process.
    
    Args:
        job_id: Unique job identifier
        image_bytes: Raw image bytes
        image_hash: Hash of the image for caching
    
    Returns:
        Dictionary with analysis results
    """
    logger.info(f"Starting analysis for job {job_id}")
    
    try:
        # Update job status to PROCESSING
        set_job_status(job_id, JobStatus.PROCESSING)
        
        # Load model (cached after first load)
        load_model()
        
        # Convert bytes to image
        image = bytes_to_image(image_bytes)
        
        # Classify the image
        result = classify_image(image)
        
        # Cache the result
        set_cached_result(image_hash, result, ttl=settings.CACHE_TTL_SECONDS)
        
        # Update job status to COMPLETED
        set_job_status(job_id, JobStatus.COMPLETED, result=result)
        
        logger.info(f"Analysis completed for job {job_id}: {result}")
        return result
    
    except Exception as e:
        logger.error(f"Error analyzing image for job {job_id}: {str(e)}")
        error_msg = str(e)
        
        # Update job status to FAILED
        set_job_status(job_id, JobStatus.FAILED, error=error_msg)
        
        raise


def set_job_status(
    job_id: str,
    status: JobStatus,
    result: Dict[str, Any] = None,
    error: str = None
):
    """
    Set job status in Redis.
    
    Args:
        job_id: Unique job identifier
        status: Job status
        result: Analysis result (for COMPLETED status)
        error: Error message (for FAILED status)
    """
    try:
        job_data = {
            "job_id": job_id,
            "status": status.value,
        }
        
        if result:
            job_data["result"] = result
        
        if error:
            job_data["error"] = error
        
        # Store in Redis with TTL (24 hours)
        redis_conn.setex(
            f"job:{job_id}",
            86400,  # 24 hours
            json.dumps(job_data)
        )
        
        logger.info(f"Job {job_id} status set to {status.value}")
    
    except Exception as e:
        logger.error(f"Error setting job status: {str(e)}")
        raise


def get_job_status(job_id: str) -> Dict[str, Any]:
    """
    Get job status from Redis.
    
    Args:
        job_id: Unique job identifier
    
    Returns:
        Dictionary with job data
    
    Raises:
        ValueError: If job not found
    """
    try:
        job_data = redis_conn.get(f"job:{job_id}")
        
        if not job_data:
            raise ValueError(f"Job {job_id} not found")
        
        return json.loads(job_data)
    
    except json.JSONDecodeError as e:
        logger.error(f"Error decoding job data: {str(e)}")
        raise ValueError("Invalid job data")
    except Exception as e:
        logger.error(f"Error getting job status: {str(e)}")
        raise


def get_cached_result(image_hash: str) -> Dict[str, Any]:
    """
    Get cached analysis result from Redis.
    
    Args:
        image_hash: Hash of the image
    
    Returns:
        Cached result dictionary or None if not found
    """
    try:
        cached_data = redis_conn.get(f"cache:{image_hash}")
        
        if cached_data:
            logger.info(f"Cache hit for image hash {image_hash}")
            return json.loads(cached_data)
        
        logger.info(f"Cache miss for image hash {image_hash}")
        return None
    
    except Exception as e:
        logger.error(f"Error getting cached result: {str(e)}")
        return None


def set_cached_result(image_hash: str, result: Dict[str, Any], ttl: int = 3600):
    """
    Cache analysis result in Redis.
    
    Args:
        image_hash: Hash of the image
        result: Analysis result
        ttl: Time-to-live in seconds
    """
    try:
        redis_conn.setex(
            f"cache:{image_hash}",
            ttl,
            json.dumps(result)
        )
        logger.info(f"Result cached for image hash {image_hash} (TTL: {ttl}s)")
    
    except Exception as e:
        logger.error(f"Error caching result: {str(e)}")


async def enqueue_analysis_job(job_id: str, image_bytes: bytes, image_hash: str) -> str:
    """
    Enqueue an image analysis job to RQ.
    
    Args:
        job_id: Unique job identifier
        image_bytes: Raw image bytes
        image_hash: Hash of the image
    
    Returns:
        Job ID
    """
    try:
        # Set initial job status
        set_job_status(job_id, JobStatus.PENDING)
        
        # Enqueue the job
        job = task_queue.enqueue(
            analyze_image_task,
            job_id,
            image_bytes,
            image_hash,
            job_timeout='300s',  # 5 minutes timeout
            result_ttl=86400,     # Keep result for 24 hours
            failure_ttl=86400     # Keep failure info for 24 hours
        )
        
        logger.info(f"Job {job_id} enqueued successfully (RQ job: {job.id})")
        return job_id
    
    except Exception as e:
        logger.error(f"Error enqueueing job: {str(e)}")
        raise
