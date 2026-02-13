# Testing Guide

This document provides comprehensive testing instructions for the AI Image Analysis API.

## Quick Test

### Prerequisites
- Docker and Docker Compose installed
- Internet connection for downloading dependencies

### Start the Application

```bash
# Build and start all services
docker-compose up --build

# Or run in detached mode
docker-compose up -d --build
```

Wait for all services to be healthy (about 2-3 minutes on first run for downloading PyTorch models).

### Run Manual Tests

```bash
# Install test dependencies (if not in container)
pip install requests Pillow

# Run the test script
python test_manual.py
```

## Testing Without Docker

If you want to test locally without Docker:

### 1. Start Redis

```bash
# Using Docker
docker run -d -p 6379:6379 redis:6-alpine

# Or use a local Redis installation
redis-server
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Start RQ Worker

```bash
# In one terminal
rq worker -u redis://localhost:6379/0 default
```

### 4. Start FastAPI Server

```bash
# In another terminal
uvicorn app.main:app --reload
```

### 5. Run Tests

```bash
# Unit tests
pytest tests/test_units.py -v

# API tests (requires running API)
pytest tests/test_api.py -v

# Manual test script
python test_manual.py
```

## API Endpoint Testing

### Using curl

#### 1. Health Check

```bash
curl http://localhost:8000/health
```

#### 2. Submit Image for Analysis

```bash
# Create a base64 encoded image first
python -c "import base64; from PIL import Image; from io import BytesIO; img = Image.new('RGB', (100,100), 'red'); buf = BytesIO(); img.save(buf, 'JPEG'); print(base64.b64encode(buf.getvalue()).decode())" > image_base64.txt

# Submit the image
curl -X POST http://localhost:8000/analyze-image \
  -H "Content-Type: application/json" \
  -d "{\"image_data\": \"$(cat image_base64.txt)\"}"
```

#### 3. Check Job Status

```bash
# Replace JOB_ID with the job_id from previous response
curl http://localhost:8000/analysis-status/JOB_ID
```

### Using Python

```python
import requests
import base64
from PIL import Image
from io import BytesIO

# Create test image
img = Image.new('RGB', (100, 100), 'blue')
buf = BytesIO()
img.save(buf, format='JPEG')
image_data = base64.b64encode(buf.getvalue()).decode()

# Submit for analysis
response = requests.post(
    'http://localhost:8000/analyze-image',
    json={'image_data': image_data}
)
print(response.json())

# Get job status
job_id = response.json()['job_id']
status_response = requests.get(f'http://localhost:8000/analysis-status/{job_id}')
print(status_response.json())
```

### Using Postman

1. Import the API using OpenAPI spec at `http://localhost:8000/docs`
2. Create new requests:
   - GET `http://localhost:8000/health`
   - POST `http://localhost:8000/analyze-image` with JSON body
   - GET `http://localhost:8000/analysis-status/{job_id}`

## Test Scenarios

### 1. Cache Testing

Submit the same image twice:

```bash
# First submission - should enqueue job
response1=$(curl -X POST http://localhost:8000/analyze-image -H "Content-Type: application/json" -d '{"image_data": "base64_data"}')

# Second submission of same image - should hit cache
response2=$(curl -X POST http://localhost:8000/analyze-image -H "Content-Type: application/json" -d '{"image_data": "base64_data"}')
```

### 2. Rate Limiting Testing

Make rapid requests from same IP:

```bash
for i in {1..10}; do
  curl -X POST http://localhost:8000/analyze-image \
    -H "Content-Type: application/json" \
    -d '{"image_data": "data"}' &
done
```

Expected: After 5 requests, you should get 429 status code.

### 3. Error Handling

```bash
# Invalid base64
curl -X POST http://localhost:8000/analyze-image \
  -H "Content-Type: application/json" \
  -d '{"image_data": "invalid!!!"}'

# Invalid job ID
curl http://localhost:8000/analysis-status/invalid-id

# No image data
curl -X POST http://localhost:8000/analyze-image \
  -H "Content-Type: application/json" \
  -d '{}'
```

## Monitoring

### View Logs

```bash
# All services
docker-compose logs -f

# Specific service
docker-compose logs -f api
docker-compose logs -f worker
docker-compose logs -f redis
```

### Check Service Status

```bash
docker-compose ps
```

### Redis Inspection

```bash
# Connect to Redis
docker-compose exec redis redis-cli

# Check keys
KEYS *

# Check job data
GET job:JOB_ID

# Check cache
GET cache:IMAGE_HASH

# Check rate limit data
ZRANGE rate_limit:IP_ADDRESS 0 -1 WITHSCORES
```

## Performance Testing

### Using Apache Bench (ab)

```bash
# Install Apache Bench
# Windows: Download from Apache website
# Linux: apt-get install apache2-utils
# Mac: brew install httpie

# Simple load test
ab -n 100 -c 10 http://localhost:8000/health
```

### Using wrk

```bash
# Install wrk
# https://github.com/wg/wrk

# Load test
wrk -t12 -c400 -d30s http://localhost:8000/health
```

## Automated Testing

### Run Full Test Suite

```bash
# With coverage
pytest tests/ --cov=app --cov-report=html

# View coverage report
# Open htmlcov/index.html in browser
```

### Continuous Testing

```bash
# Watch mode (requires pytest-watch)
pip install pytest-watch
ptw tests/
```

## Troubleshooting

### Port Already in Use

```bash
# Find process using port 8000
netstat -ano | findstr :8000  # Windows
lsof -i :8000  # Linux/Mac

# Stop Docker containers
docker-compose down
```

### Redis Connection Issues

```bash
# Check Redis is running
docker-compose ps redis

# Test Redis connection
docker-compose exec redis redis-cli ping
```

### Worker Not Processing Jobs

```bash
# Check worker logs
docker-compose logs worker

# Restart worker
docker-compose restart worker

# Check RQ queue
docker-compose exec redis redis-cli
> LLEN rq:queue:default
```

### Model Download Issues

If PyTorch model download fails:

```bash
# Pre-download models
python -c "from torchvision import models; models.mobilenet_v2(pretrained=True)"
```

## Expected Results

### Successful Test Run

```
✅ Health check: PASS
✅ Root endpoint: PASS
✅ Image analysis submission: PASS (job_id received)
✅ Job status check: PASS (result received)
✅ Rate limiting: PASS (429 after limit)
✅ Error handling: PASS (appropriate errors)
```

### Performance Benchmarks

- API response time: < 50ms (job submission)
- Image analysis: 2-5 seconds (CPU, MobileNetV2)
- Cache lookup: < 10ms
- Rate limit check: < 5ms

## Notes

- First request may be slower due to model loading
- PyTorch download can take 5-10 minutes on first build
- Rate limits are per IP address
- Cache TTL is 1 hour by default
- Jobs are kept for 24 hours
