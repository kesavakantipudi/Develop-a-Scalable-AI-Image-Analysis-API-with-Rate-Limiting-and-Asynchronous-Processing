"""
Pydantic models for request/response validation.
"""
from pydantic import BaseModel, Field, validator
from typing import Optional, Dict, Any
from enum import Enum
import base64


class JobStatus(str, Enum):
    """Enumeration of possible job statuses."""
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class AnalyzeImageRequest(BaseModel):
    """Request model for image analysis submission."""
    image_data: Optional[str] = Field(
        None,
        description="Base64 encoded image string"
    )
    image_url: Optional[str] = Field(
        None,
        description="URL to download the image from"
    )
    
    @validator('image_url')
    def validate_image_url(cls, v, values):
        """Validate that either image_data or image_url is provided."""
        if v is None and values.get('image_data') is None:
            raise ValueError("Either image_data or image_url must be provided")
        if v is not None and values.get('image_data') is not None:
            raise ValueError("Provide either image_data or image_url, not both")
        return v
    
    @validator('image_data')
    def validate_base64(cls, v):
        """Validate that image_data is valid base64."""
        if v is not None:
            try:
                base64.b64decode(v)
            except Exception:
                raise ValueError("image_data must be valid base64 encoded string")
        return v
    
    class Config:
        schema_extra = {
            "example": {
                "image_data": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
            }
        }


class AnalyzeImageResponse(BaseModel):
    """Response model for successful image analysis submission."""
    job_id: str = Field(..., description="Unique identifier for the analysis job")
    status: JobStatus = Field(..., description="Current status of the job")
    
    class Config:
        schema_extra = {
            "example": {
                "job_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "PENDING"
            }
        }


class AnalysisResult(BaseModel):
    """Model for analysis result data."""
    label: str = Field(..., description="Classification label")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Confidence score (0-1)")
    
    class Config:
        schema_extra = {
            "example": {
                "label": "cat",
                "confidence": 0.98
            }
        }


class JobStatusResponse(BaseModel):
    """Response model for job status query."""
    job_id: str = Field(..., description="Unique identifier for the analysis job")
    status: JobStatus = Field(..., description="Current status of the job")
    result: Optional[AnalysisResult] = Field(
        None,
        description="Analysis result (only available when status is COMPLETED)"
    )
    error: Optional[str] = Field(
        None,
        description="Error message (only available when status is FAILED)"
    )
    cached: Optional[bool] = Field(
        None,
        description="Whether the result was retrieved from cache"
    )
    
    class Config:
        schema_extra = {
            "example": {
                "job_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "COMPLETED",
                "result": {
                    "label": "cat",
                    "confidence": 0.98
                },
                "cached": False
            }
        }


class ErrorResponse(BaseModel):
    """Standard error response model."""
    detail: str = Field(..., description="Error message")
    
    class Config:
        schema_extra = {
            "example": {
                "detail": "Invalid image format"
            }
        }


class HealthResponse(BaseModel):
    """Health check response model."""
    status: str = Field(..., description="Health status")
    redis_connected: bool = Field(..., description="Redis connection status")
    
    class Config:
        schema_extra = {
            "example": {
                "status": "healthy",
                "redis_connected": True
            }
        }
