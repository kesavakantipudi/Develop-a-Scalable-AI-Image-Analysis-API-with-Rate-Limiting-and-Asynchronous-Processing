"""
Unit tests for core logic, rate limiting, and utility functions.
"""
import pytest
from unittest.mock import Mock, patch, MagicMock
from PIL import Image
from io import BytesIO
import base64
import hashlib

from app.core.utils import get_image_hash, validate_image_format, image_to_bytes, bytes_to_image
from app.services import get_image_hash_from_bytes, load_image_from_request
from app.models import JobStatus


class TestUtilityFunctions:
    """Test utility functions."""
    
    def test_get_image_hash(self):
        """Test image hash generation."""
        test_data = b"test image data"
        expected_hash = hashlib.sha256(test_data).hexdigest()
        
        result = get_image_hash(test_data)
        assert result == expected_hash
        assert len(result) == 64  # SHA-256 produces 64 character hex
    
    def test_get_image_hash_consistency(self):
        """Test that same data produces same hash."""
        test_data = b"consistent data"
        hash1 = get_image_hash(test_data)
        hash2 = get_image_hash(test_data)
        
        assert hash1 == hash2
    
    def test_validate_image_format_valid(self):
        """Test image format validation with valid format."""
        image = Image.new('RGB', (100, 100))
        image.format = 'JPEG'
        
        result = validate_image_format(image, ['JPEG', 'PNG'])
        assert result is True
    
    def test_validate_image_format_invalid(self):
        """Test image format validation with invalid format."""
        image = Image.new('RGB', (100, 100))
        image.format = 'BMP'
        
        result = validate_image_format(image, ['JPEG', 'PNG'])
        assert result is False
    
    def test_image_to_bytes_and_back(self):
        """Test converting image to bytes and back."""
        # Create test image
        original_image = Image.new('RGB', (50, 50), color='red')
        
        # Convert to bytes
        image_bytes = image_to_bytes(original_image, format='JPEG')
        assert isinstance(image_bytes, bytes)
        assert len(image_bytes) > 0
        
        # Convert back to image
        restored_image = bytes_to_image(image_bytes)
        assert restored_image.size == original_image.size
        assert restored_image.mode == 'RGB'


class TestLoadImageFromRequest:
    """Test image loading from request data."""
    
    def test_load_from_base64(self):
        """Test loading image from base64 data."""
        # Create a small test image
        test_image = Image.new('RGB', (10, 10), color='blue')
        buffer = BytesIO()
        test_image.save(buffer, format='JPEG')
        image_bytes = buffer.getvalue()
        
        # Encode to base64
        base64_data = base64.b64encode(image_bytes).decode('utf-8')
        
        # Load image
        loaded_image, loaded_bytes = load_image_from_request(base64_data, None)
        
        assert loaded_image.size == (10, 10)
        assert loaded_image.mode == 'RGB'
        assert loaded_bytes == image_bytes
    
    @patch('app.services.requests.get')
    def test_load_from_url(self, mock_get):
        """Test loading image from URL."""
        # Create test image
        test_image = Image.new('RGB', (10, 10), color='green')
        buffer = BytesIO()
        test_image.save(buffer, format='JPEG')
        image_bytes = buffer.getvalue()
        
        # Mock HTTP response
        mock_response = Mock()
        mock_response.content = image_bytes
        mock_response.headers = {'content-type': 'image/jpeg'}
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response
        
        # Load image
        loaded_image, loaded_bytes = load_image_from_request(None, "http://example.com/image.jpg")
        
        assert loaded_image.size == (10, 10)
        assert loaded_image.mode == 'RGB'
        mock_get.assert_called_once()
    
    def test_load_invalid_base64(self):
        """Test error handling for invalid base64."""
        with pytest.raises(ValueError):
            load_image_from_request("invalid_base64!!!", None)
    
    def test_load_neither_provided(self):
        """Test error when neither data nor URL provided."""
        with pytest.raises(ValueError, match="Either image_data or image_url must be provided"):
            load_image_from_request(None, None)


class TestRateLimiting:
    """Test rate limiting logic."""
    
    @patch('app.dependencies.redis.Redis')
    def test_rate_limit_within_threshold(self, mock_redis_class):
        """Test that requests within limit are allowed."""
        from app.dependencies import rate_limit_check
        from fastapi import Request
        
        # Mock Redis client
        mock_redis = MagicMock()
        mock_redis.zremrangebyscore.return_value = None
        mock_redis.zcard.return_value = 3  # 3 requests in window
        mock_redis.zadd.return_value = None
        mock_redis.expire.return_value = None
        mock_redis_class.return_value = mock_redis
        
        # Mock request
        mock_request = Mock(spec=Request)
        mock_request.client.host = "192.168.1.1"
        mock_request.headers = {}
        
        # Should not raise exception
        import asyncio
        asyncio.run(rate_limit_check(mock_request))
    
    @patch('app.dependencies.redis.Redis')
    def test_rate_limit_exceeded(self, mock_redis_class):
        """Test that requests exceeding limit are rejected."""
        from app.dependencies import rate_limit_check
        from fastapi import Request, HTTPException
        
        # Mock Redis client
        mock_redis = MagicMock()
        mock_redis.zremrangebyscore.return_value = None
        mock_redis.zcard.return_value = 10  # 10 requests (exceeds limit of 5)
        mock_redis.zrange.return_value = [(str(1234567890), 1234567890)]
        mock_redis_class.return_value = mock_redis
        
        # Mock request
        mock_request = Mock(spec=Request)
        mock_request.client.host = "192.168.1.1"
        mock_request.headers = {}
        
        # Should raise HTTPException with 429 status
        with pytest.raises(HTTPException) as exc_info:
            import asyncio
            asyncio.run(rate_limit_check(mock_request))
        
        assert exc_info.value.status_code == 429


class TestJobStatus:
    """Test job status enumeration."""
    
    def test_job_status_values(self):
        """Test that job status enum has correct values."""
        assert JobStatus.PENDING.value == "PENDING"
        assert JobStatus.PROCESSING.value == "PROCESSING"
        assert JobStatus.COMPLETED.value == "COMPLETED"
        assert JobStatus.FAILED.value == "FAILED"
    
    def test_job_status_comparison(self):
        """Test job status comparison."""
        status1 = JobStatus.PENDING
        status2 = JobStatus.PENDING
        status3 = JobStatus.COMPLETED
        
        assert status1 == status2
        assert status1 != status3


class TestImageHashing:
    """Test image hashing for caching."""
    
    def test_hash_consistency(self):
        """Test that same image produces same hash."""
        image_data = b"test image bytes"
        
        hash1 = get_image_hash_from_bytes(image_data)
        hash2 = get_image_hash_from_bytes(image_data)
        
        assert hash1 == hash2
    
    def test_different_images_different_hashes(self):
        """Test that different images produce different hashes."""
        image1_data = b"image one"
        image2_data = b"image two"
        
        hash1 = get_image_hash_from_bytes(image1_data)
        hash2 = get_image_hash_from_bytes(image2_data)
        
        assert hash1 != hash2


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
