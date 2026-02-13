"""
Utility functions for the Image Analysis API.
"""
import hashlib
import logging
import sys
from PIL import Image
from io import BytesIO
from typing import Optional


def setup_logging(level: str = "INFO") -> logging.Logger:
    """
    Configure structured logging for the application.
    
    Args:
        level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
    
    Returns:
        Configured logger instance
    """
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.StreamHandler(sys.stdout)
        ]
    )
    logger = logging.getLogger("image_analysis_api")
    return logger


def get_image_hash(image_bytes: bytes) -> str:
    """
    Generate SHA-256 hash of image bytes for cache key.
    
    Args:
        image_bytes: Raw image bytes
    
    Returns:
        Hexadecimal hash string
    """
    return hashlib.sha256(image_bytes).hexdigest()


def validate_image_format(image: Image.Image, allowed_formats: list) -> bool:
    """
    Validate that image format is allowed.
    
    Args:
        image: PIL Image object
        allowed_formats: List of allowed format strings
    
    Returns:
        True if format is allowed, False otherwise
    """
    return image.format in allowed_formats


def resize_image_if_needed(image: Image.Image, max_size: tuple = (224, 224)) -> Image.Image:
    """
    Resize image to max dimensions while maintaining aspect ratio.
    
    Args:
        image: PIL Image object
        max_size: Maximum (width, height) tuple
    
    Returns:
        Resized PIL Image object
    """
    image.thumbnail(max_size, Image.Resampling.LANCZOS)
    return image


def image_to_bytes(image: Image.Image, format: str = "JPEG") -> bytes:
    """
    Convert PIL Image to bytes.
    
    Args:
        image: PIL Image object
        format: Image format for encoding
    
    Returns:
        Image as bytes
    """
    buffer = BytesIO()
    # Convert RGBA to RGB if saving as JPEG
    if format.upper() == "JPEG" and image.mode == "RGBA":
        image = image.convert("RGB")
    image.save(buffer, format=format)
    return buffer.getvalue()


def bytes_to_image(image_bytes: bytes) -> Image.Image:
    """
    Convert bytes to PIL Image.
    
    Args:
        image_bytes: Raw image bytes
    
    Returns:
        PIL Image object
    """
    return Image.open(BytesIO(image_bytes))


logger = setup_logging()
