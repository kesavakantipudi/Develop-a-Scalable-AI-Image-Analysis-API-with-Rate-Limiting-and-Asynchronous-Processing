"""
Integration tests for API endpoints.
"""
import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, MagicMock, Mock
import base64
from PIL import Image
from io import BytesIO
import json

from app.main import app
from app.models import JobStatus


# Test client
client = TestClient(app)


def create_test_image_base64(size=(50, 50), color='red') -> str:
    """Helper function to create a test image as base64."""
    image = Image.new('RGB', size, color=color)
    buffer = BytesIO()
    image.save(buffer, format='JPEG')
    image_bytes = buffer.getvalue()
    return base64.b64encode(image_bytes).decode('utf-8')


class TestHealthEndpoint:
    """Test health check endpoint."""
    
    @patch('app.main.check_redis_health')
    def test_health_check_healthy(self, mock_health):
        """Test health check when Redis is healthy."""
        mock_health.return_value = True
        
        response = client.get("/health")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "healthy"
        assert data["redis_connected"] is True
    
    @patch('app.main.check_redis_health')
    def test_health_check_degraded(self, mock_health):
        """Test health check when Redis is down."""
        mock_health.return_value = False
        
        response = client.get("/health")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "degraded"
        assert data["redis_connected"] is False


class TestRootEndpoint:
    """Test root endpoint."""
    
    def test_root_endpoint(self):
        """Test root endpoint returns API information."""
        response = client.get("/")
        
        assert response.status_code == 200
        data = response.json()
        assert "name" in data
        assert "version" in data
        assert "documentation" in data
        assert "endpoints" in data


class TestAnalyzeImageEndpoint:
    """Test image analysis submission endpoint."""
    
    @patch('app.main.enqueue_analysis_job')
    @patch('app.main.get_cached_result')
    @patch('app.dependencies.redis.Redis')
    def test_analyze_image_success(self, mock_redis_class, mock_cached, mock_enqueue):
        """Test successful image analysis submission."""
        # Setup mocks
        mock_redis = MagicMock()
        mock_redis.zremrangebyscore.return_value = None
        mock_redis.zcard.return_value = 0
        mock_redis.zadd.return_value = None
        mock_redis.expire.return_value = None
        mock_redis_class.return_value = mock_redis
        
        mock_cached.return_value = None  # No cache hit
        mock_enqueue.return_value = "test-job-id"
        
        # Create test image
        base64_image = create_test_image_base64()
        
        # Make request
        response = client.post(
            "/analyze-image",
            json={"image_data": base64_image}
        )
        
        assert response.status_code == 202
        data = response.json()
        assert "job_id" in data
        assert data["status"] == "PENDING"
    
    @patch('app.main.get_cached_result')
    @patch('app.main.set_job_status')
    @patch('app.dependencies.redis.Redis')
    def test_analyze_image_cache_hit(self, mock_redis_class, mock_set_status, mock_cached):
        """Test image analysis with cache hit."""
        # Setup mocks
        mock_redis = MagicMock()
        mock_redis.zremrangebyscore.return_value = None
        mock_redis.zcard.return_value = 0
        mock_redis.zadd.return_value = None
        mock_redis.expire.return_value = None
        mock_redis_class.return_value = mock_redis
        
        mock_cached.return_value = {"label": "cat", "confidence": 0.95}
        mock_set_status.return_value = None
        
        # Create test image
        base64_image = create_test_image_base64()
        
        # Make request
        response = client.post(
            "/analyze-image",
            json={"image_data": base64_image}
        )
        
        assert response.status_code == 202
        data = response.json()
        assert "job_id" in data
        # With cache hit, status should be COMPLETED immediately
        assert data["status"] == "COMPLETED"
    
    @patch('app.dependencies.redis.Redis')
    def test_analyze_image_invalid_base64(self, mock_redis_class):
        """Test image analysis with invalid base64."""
        # Setup mocks
        mock_redis = MagicMock()
        mock_redis.zremrangebyscore.return_value = None
        mock_redis.zcard.return_value = 0
        mock_redis.zadd.return_value = None
        mock_redis.expire.return_value = None
        mock_redis_class.return_value = mock_redis
        
        # Make request with invalid base64
        response = client.post(
            "/analyze-image",
            json={"image_data": "not-valid-base64!!!"}
        )
        
        assert response.status_code == 400
        data = response.json()
        assert "detail" in data
    
    @patch('app.dependencies.redis.Redis')
    def test_analyze_image_no_data_provided(self, mock_redis_class):
        """Test image analysis without image data."""
        # Setup mocks
        mock_redis = MagicMock()
        mock_redis.zremrangebyscore.return_value = None
        mock_redis.zcard.return_value = 0
        mock_redis.zadd.return_value = None
        mock_redis.expire.return_value = None
        mock_redis_class.return_value = mock_redis
        
        # Make request without image data
        response = client.post(
            "/analyze-image",
            json={}
        )
        
        assert response.status_code == 422  # Validation error
    
    @patch('app.dependencies.redis.Redis')
    def test_rate_limit_exceeded(self, mock_redis_class):
        """Test rate limiting enforcement."""
        # Setup mocks to simulate rate limit exceeded
        mock_redis = MagicMock()
        mock_redis.zremrangebyscore.return_value = None
        mock_redis.zcard.return_value = 10  # Exceeds limit
        mock_redis.zrange.return_value = [(str(1234567890), 1234567890)]
        mock_redis_class.return_value = mock_redis
        
        # Create test image
        base64_image = create_test_image_base64()
        
        # Make request
        response = client.post(
            "/analyze-image",
            json={"image_data": base64_image}
        )
        
        assert response.status_code == 429
        data = response.json()
        assert "detail" in data
        assert "Retry-After" in response.headers


class TestAnalysisStatusEndpoint:
    """Test job status retrieval endpoint."""
    
    @patch('app.main.get_job_status')
    def test_get_status_pending(self, mock_get_status):
        """Test getting status of pending job."""
        mock_get_status.return_value = {
            "job_id": "550e8400-e29b-41d4-a716-446655440000",
            "status": "PENDING"
        }
        
        response = client.get("/analysis-status/550e8400-e29b-41d4-a716-446655440000")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "PENDING"
        assert data["job_id"] == "550e8400-e29b-41d4-a716-446655440000"
    
    @patch('app.main.get_job_status')
    def test_get_status_completed(self, mock_get_status):
        """Test getting status of completed job."""
        mock_get_status.return_value = {
            "job_id": "550e8400-e29b-41d4-a716-446655440000",
            "status": "COMPLETED",
            "result": {
                "label": "dog",
                "confidence": 0.92
            }
        }
        
        response = client.get("/analysis-status/550e8400-e29b-41d4-a716-446655440000")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "COMPLETED"
        assert "result" in data
        assert data["result"]["label"] == "dog"
        assert data["result"]["confidence"] == 0.92
    
    @patch('app.main.get_job_status')
    def test_get_status_failed(self, mock_get_status):
        """Test getting status of failed job."""
        mock_get_status.return_value = {
            "job_id": "550e8400-e29b-41d4-a716-446655440000",
            "status": "FAILED",
            "error": "Model inference failed"
        }
        
        response = client.get("/analysis-status/550e8400-e29b-41d4-a716-446655440000")
        
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "FAILED"
        assert "error" in data
        assert data["error"] == "Model inference failed"
    
    def test_get_status_invalid_job_id(self):
        """Test getting status with invalid job ID format."""
        response = client.get("/analysis-status/invalid-job-id")
        
        assert response.status_code == 400
        data = response.json()
        assert "detail" in data
    
    @patch('app.main.get_job_status')
    def test_get_status_not_found(self, mock_get_status):
        """Test getting status of non-existent job."""
        mock_get_status.side_effect = ValueError("Job not found")
        
        response = client.get("/analysis-status/550e8400-e29b-41d4-a716-446655440000")
        
        assert response.status_code == 404
        data = response.json()
        assert "detail" in data


class TestEndToEndFlow:
    """Test complete end-to-end workflow."""
    
    @patch('app.main.enqueue_analysis_job')
    @patch('app.main.get_job_status')
    @patch('app.main.get_cached_result')
    @patch('app.dependencies.redis.Redis')
    def test_full_workflow(self, mock_redis_class, mock_cached, mock_get_status, mock_enqueue):
        """Test submitting job and retrieving result."""
        # Setup mocks
        mock_redis = MagicMock()
        mock_redis.zremrangebyscore.return_value = None
        mock_redis.zcard.return_value = 0
        mock_redis.zadd.return_value = None
        mock_redis.expire.return_value = None
        mock_redis_class.return_value = mock_redis
        
        mock_cached.return_value = None
        test_job_id = "550e8400-e29b-41d4-a716-446655440000"
        mock_enqueue.return_value = test_job_id
        
        # Create test image
        base64_image = create_test_image_base64()
        
        # Step 1: Submit image for analysis
        response = client.post(
            "/analyze-image",
            json={"image_data": base64_image}
        )
        
        assert response.status_code == 202
        job_data = response.json()
        job_id = job_data["job_id"]
        
        # Step 2: Check job status (mock as completed)
        mock_get_status.return_value = {
            "job_id": job_id,
            "status": "COMPLETED",
            "result": {
                "label": "tabby_cat",
                "confidence": 0.89
            }
        }
        
        response = client.get(f"/analysis-status/{job_id}")
        
        assert response.status_code == 200
        status_data = response.json()
        assert status_data["status"] == "COMPLETED"
        assert status_data["result"]["label"] == "tabby_cat"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
