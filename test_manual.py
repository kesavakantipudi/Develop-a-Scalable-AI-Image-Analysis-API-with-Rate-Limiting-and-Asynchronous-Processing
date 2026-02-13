#!/usr/bin/env python
"""
Manual test script for the Image Analysis API.
Run this script to test the API endpoints manually without full Docker setup.
"""
import base64
import requests
import time
from PIL import Image
from io import BytesIO
import json


def create_test_image(size=(100, 100), color='red'):
    """Create a small test image and return base64 encoded string."""
    image = Image.new('RGB', size, color=color)
    buffer = BytesIO()
    image.save(buffer, format='JPEG')
    image_bytes = buffer.getvalue()
    return base64.b64encode(image_bytes).decode('utf-8')


def test_health_endpoint(base_url="http://localhost:8000"):
    """Test the health check endpoint."""
    print("\n=== Testing Health Endpoint ===")
    try:
        response = requests.get(f"{base_url}/health")
        print(f"Status Code: {response.status_code}")
        print(f"Response: {json.dumps(response.json(), indent=2)}")
        return response.status_code == 200
    except Exception as e:
        print(f"Error: {e}")
        return False


def test_root_endpoint(base_url="http://localhost:8000"):
    """Test the root endpoint."""
    print("\n=== Testing Root Endpoint ===")
    try:
        response = requests.get(base_url)
        print(f"Status Code: {response.status_code}")
        print(f"Response: {json.dumps(response.json(), indent=2)}")
        return response.status_code == 200
    except Exception as e:
        print(f"Error: {e}")
        return False


def test_analyze_image(base_url="http://localhost:8000"):
    """Test image analysis submission."""
    print("\n=== Testing Image Analysis Submission ===")
    
    # Create test image
    print("Creating test image...")
    image_data = create_test_image(size=(50, 50), color='blue')
    
    # Submit for analysis
    print("Submitting image for analysis...")
    try:
        response = requests.post(
            f"{base_url}/analyze-image",
            json={"image_data": image_data}
        )
        print(f"Status Code: {response.status_code}")
        print(f"Response: {json.dumps(response.json(), indent=2)}")
        
        if response.status_code == 202:
            return response.json()['job_id']
        return None
    except Exception as e:
        print(f"Error: {e}")
        return None


def test_job_status(job_id, base_url="http://localhost:8000", max_wait=30):
    """Test job status retrieval and wait for completion."""
    print(f"\n=== Testing Job Status for {job_id} ===")
    
    start_time = time.time()
    while time.time() - start_time < max_wait:
        try:
            response = requests.get(f"{base_url}/analysis-status/{job_id}")
            print(f"Status Code: {response.status_code}")
            data = response.json()
            print(f"Response: {json.dumps(data, indent=2)}")
            
            if data['status'] in ['COMPLETED', 'FAILED']:
                return data
            
            print("Job still processing, waiting 2 seconds...")
            time.sleep(2)
        except Exception as e:
            print(f"Error: {e}")
            return None
    
    print("Timeout waiting for job completion")
    return None


def test_rate_limiting(base_url="http://localhost:8000"):
    """Test rate limiting by making multiple rapid requests."""
    print("\n=== Testing Rate Limiting ===")
    print("Making 10 rapid requests to trigger rate limit...")
    
    image_data = create_test_image(size=(20, 20), color='green')
    
    for i in range(10):
        try:
            response = requests.post(
                f"{base_url}/analyze-image",
                json={"image_data": image_data}
            )
            print(f"Request {i+1}: Status {response.status_code}")
            
            if response.status_code == 429:
                print(f"Rate limit triggered!")
                print(f"Response: {response.json()}")
                retry_after = response.headers.get('Retry-After')
                if retry_after:
                    print(f"Retry-After: {retry_after} seconds")
                return True
        except Exception as e:
            print(f"Error: {e}")
        
        time.sleep(0.5)
    
    print("Rate limit not triggered (may need to adjust timing)")
    return False


def test_invalid_requests(base_url="http://localhost:8000"):
    """Test error handling with invalid requests."""
    print("\n=== Testing Invalid Requests ===")
    
    # Test 1: No image data
    print("\nTest 1: No image data")
    try:
        response = requests.post(
            f"{base_url}/analyze-image",
            json={}
        )
        print(f"Status Code: {response.status_code}")
        print(f"Response: {response.json()}")
    except Exception as e:
        print(f"Error: {e}")
    
    # Test 2: Invalid base64
    print("\nTest 2: Invalid base64")
    try:
        response = requests.post(
            f"{base_url}/analyze-image",
            json={"image_data": "invalid_base64!!!"}
        )
        print(f"Status Code: {response.status_code}")
        print(f"Response: {response.json()}")
    except Exception as e:
        print(f"Error: {e}")
    
    # Test 3: Invalid job ID format
    print("\nTest 3: Invalid job ID format")
    try:
        response = requests.get(f"{base_url}/analysis-status/invalid-id")
        print(f"Status Code: {response.status_code}")
        print(f"Response: {response.json()}")
    except Exception as e:
        print(f"Error: {e}")


def run_all_tests(base_url="http://localhost:8000"):
    """Run complete test suite."""
    print("=" * 60)
    print("AI Image Analysis API - Test Suite")
    print("=" * 60)
    print(f"Testing API at: {base_url}")
    
    # Test health and root
    health_ok = test_health_endpoint(base_url)
    root_ok = test_root_endpoint(base_url)
    
    if not health_ok:
        print("\n⚠️  Warning: Health check failed. Is the API running?")
        print("Start the API with: docker-compose up")
        return
    
    # Test normal flow
    job_id = test_analyze_image(base_url)
    if job_id:
        result = test_job_status(job_id, base_url)
        if result:
            print(f"\n✅ Image analysis completed successfully!")
    
    # Test error handling
    test_invalid_requests(base_url)
    
    # Test rate limiting
    test_rate_limiting(base_url)
    
    print("\n" + "=" * 60)
    print("Test suite completed!")
    print("=" * 60)


if __name__ == "__main__":
    import sys
    
    base_url = "http://localhost:8000"
    if len(sys.argv) > 1:
        base_url = sys.argv[1]
    
    run_all_tests(base_url)
