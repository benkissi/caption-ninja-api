# Caption Ninja API

A powerful video transcription API built with FastAPI, Celery, and WhisperX for AI-powered caption generation with speaker diarization and word-level timestamps.

## 📋 Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Architecture](#architecture)
- [Folder Structure](#folder-structure)
- [Prerequisites](#prerequisites)
- [Setup](#setup)
- [How Components Work Together](#how-components-work-together)
- [API Documentation](#api-documentation)
- [Development](#development)
- [Production Deployment](#production-deployment)
- [Monitoring](#monitoring)
- [Troubleshooting](#troubleshooting)

## 🎯 Overview

Caption Ninja API is a microservices-based video transcription platform that leverages WhisperX for state-of-the-art speech recognition with word-level timestamps and optional speaker diarization. The system is designed for scalability, using asynchronous task processing to handle long-running transcription jobs efficiently.

## ✨ Features

- **Video Transcription**: High-accuracy transcription using WhisperX (Whisper + Alignment)
- **Word-Level Timestamps**: Precise timing information for each word
- **Speaker Diarization**: Automatic speaker identification (when HuggingFace token is provided)
- **Multi-Language Support**: Auto-detection or manual language specification
- **Async Processing**: Non-blocking task execution using Celery
- **Real-time Monitoring**: Task progress tracking with Flower dashboard
- **Versioned API**: Clean v1 API structure for future compatibility
- **Docker Support**: Fully containerized with Docker Compose
- **Health Checks**: Built-in health monitoring for all services
- **Shared Storage**: Volume-based file sharing between API and workers

## 🏗️ Architecture

The system follows a microservices architecture with distributed task processing:

```mermaid
graph TB
    subgraph "Client Layer"
        Client[Client Application]
    end

    subgraph "API Layer"
        API[FastAPI Server<br/>Port 8000]
    end

    subgraph "Message Queue"
        RabbitMQ[RabbitMQ Broker<br/>Port 5672<br/>Management: 15672]
    end

    subgraph "Worker Layer"
        Worker1[Celery Worker 1<br/>Transcription Tasks]
        Worker2[Celery Worker N<br/>Scalable]
    end

    subgraph "Storage Layer"
        Redis[Redis Backend<br/>Port 6379<br/>Task Results]
        Uploads[Shared Volume<br/>Upload Storage]
    end

    subgraph "Monitoring"
        Flower[Flower Dashboard<br/>Port 5555]
    end

    subgraph "External Services"
        Supabase[Supabase<br/>Database & Auth]
        OpenAI[OpenAI API<br/>AI Services]
        HF[HuggingFace<br/>Diarization Models]
    end

    Client -->|HTTP Request| API
    API -->|Enqueue Task| RabbitMQ
    API -->|Store/Retrieve Results| Redis
    API -->|Save Upload| Uploads
    API -->|Database Queries| Supabase

    RabbitMQ -->|Deliver Task| Worker1
    RabbitMQ -->|Deliver Task| Worker2

    Worker1 -->|Store Result| Redis
    Worker1 -->|Read File| Uploads
    Worker1 -->|Update Job Status| Supabase
    Worker1 -->|API Calls| OpenAI
    Worker1 -->|Load Models| HF

    Worker2 -->|Store Result| Redis
    Worker2 -->|Read File| Uploads

    Flower -->|Monitor| RabbitMQ
    Flower -->|Monitor| Redis

    API -->|Poll Status| Redis
    Client -->|Check Status| API

    style API fill:#4CAF50
    style Worker1 fill:#2196F3
    style Worker2 fill:#2196F3
    style RabbitMQ fill:#FF9800
    style Redis fill:#F44336
    style Flower fill:#9C27B0
```

### Request Flow

```mermaid
sequenceDiagram
    participant Client
    participant FastAPI
    participant RabbitMQ
    participant Celery Worker
    participant Redis
    participant WhisperX
    participant Supabase

    Client->>FastAPI: POST /v1/transcribe (video file)
    FastAPI->>FastAPI: Save to shared volume
    FastAPI->>RabbitMQ: Enqueue transcription task
    FastAPI-->>Client: Return job_id

    RabbitMQ->>Celery Worker: Deliver task
    Celery Worker->>Celery Worker: Load audio from shared volume
    Celery Worker->>Redis: Update status: PROGRESS (10%)

    Celery Worker->>WhisperX: Transcribe audio
    Celery Worker->>Redis: Update status: PROGRESS (25%)

    Celery Worker->>WhisperX: Align timestamps
    Celery Worker->>Redis: Update status: PROGRESS (50%)

    Celery Worker->>WhisperX: Diarize speakers (optional)
    Celery Worker->>Redis: Update status: PROGRESS (75%)

    Celery Worker->>Redis: Store final result
    Celery Worker->>Supabase: Update job status
    Celery Worker->>Celery Worker: Clean up file

    Client->>FastAPI: GET /v1/transcribe/status/{job_id}
    FastAPI->>Redis: Fetch result
    FastAPI-->>Client: Return transcription result
```

## 📁 Folder Structure

```
caption-ninja-api/
├── src/                          # Source code
│   ├── api.py                    # FastAPI application entry point
│   ├── celery_worker.py          # Celery configuration and tasks
│   ├── exceptions.py             # Custom exception definitions
│   │
│   ├── entities/                 # Data models
│   │   ├── __init__.py
│   │   └── todo.py               # Example entity
│   │
│   ├── routes/                   # API routes (versioned)
│   │   └── v1/                   # Version 1 API
│   │       ├── router.py         # Main v1 router
│   │       ├── todos/            # Todo feature module
│   │       │   ├── controller.py # Route handlers
│   │       │   ├── service.py    # Business logic
│   │       │   └── models.py     # Database models
│   │       └── transcription/    # Transcription feature module
│   │           └── controller.py # Transcription endpoints
│   │
│   └── schemas/                  # Pydantic schemas
│       ├── post.py               # Generic schemas
│       └── transcription.py      # Transcription request/response
│
├── rabbitmq/                     # RabbitMQ configuration
│   └── Dockerfile                # Custom RabbitMQ image
│
├── Dockerfile                    # API & Worker container image
├── docker-compose.yml            # Multi-container orchestration
├── pyproject.toml                # Project dependencies (uv)
├── uv.lock                       # Locked dependencies
├── main.py                       # Local development entry point
├── .env                          # Environment variables (gitignored)
├── .env.example                  # Example environment configuration
└── README.md                     # This file
```

### Key Directories

- **`src/routes/v1/`**: All API endpoints are versioned under `/v1` for future compatibility
- **`src/entities/`**: Database models and ORM definitions
- **`src/schemas/`**: Request/response validation schemas using Pydantic
- **`src/celery_worker.py`**: Contains all Celery task definitions including `transcribe_video`

## 📦 Prerequisites

Before setting up the project, ensure you have:

### Required Software

- **Python 3.11+**: For local development
- **Docker & Docker Compose**: For containerized deployment (recommended)
- **FFmpeg**: Required for audio/video processing (included in Docker image)
- **uv**: Fast Python package installer (optional, but recommended)

### Required API Keys

1. **Supabase** (Database & Authentication)

   - Create a project at [supabase.com](https://supabase.com)
   - Get your project URL and anon key

2. **OpenAI** (Optional - for AI features)

   - Get API key from [platform.openai.com](https://platform.openai.com)

3. **HuggingFace** (Optional - for speaker diarization)
   - Create account at [huggingface.co](https://huggingface.co)
   - Generate access token from settings
   - Accept pyannote/speaker-diarization model license

## 🚀 Setup

### 1. Clone the Repository

```bash
git clone <repository-url>
cd caption-ninja-api
```

### 2. Configure Environment Variables

Copy the example environment file and update with your credentials:

```bash
cp .env.example .env
```

Edit `.env` with your configuration:

```bash
# RabbitMQ Configuration
RABBITMQ_USER=customuser
RABBITMQ_PASS=custompassword

# Celery Configuration
CELERY_BROKER_URL=amqp://customuser:custompassword@rabbitmq:5672//
CELERY_BACKEND_URL=redis://redis:6379/0

# OpenAI API Configuration (Optional)
OPENAI_API_KEY=your_openai_api_key_here

# HuggingFace API Configuration (Optional - for speaker diarization)
HUGGINGFACE_TOKEN=your_huggingface_token_here

# Supabase Configuration
SUPABASE_URL=your_supabase_url_here
SUPABASE_KEY=your_supabase_anon_key_here

# API Configuration
API_HOST=0.0.0.0
API_PORT=8000
```

### 3. Choose Your Setup Method

#### Option A: Docker Compose (Recommended)

**Start all services:**

```bash
docker compose up -d
```

**View logs:**

```bash
docker compose logs -f
```

**Stop all services:**

```bash
docker compose down
```

#### Option B: Local Development

**Install dependencies:**

```bash
# Using uv (recommended)
uv sync

# Or using pip
pip install -r requirements.txt
```

**Start RabbitMQ and Redis locally:**

```bash
# Using Docker for just the infrastructure
docker compose up rabbitmq redis -d
```

**Update your `.env` for local development:**

```bash
CELERY_BROKER_URL=amqp://customuser:custompassword@localhost:5672//
CELERY_BACKEND_URL=redis://localhost:6379/0
```

**Run the API server:**

```bash
python main.py
# or
uvicorn src.api:app --reload
```

**Run the Celery worker (in a separate terminal):**

```bash
celery -A src.celery_worker.celery_app worker --loglevel=info
```

**Run Flower monitoring (optional, in another terminal):**

```bash
celery -A src.celery_worker.celery_app flower
```

## 🔄 How Components Work Together

### 1. **FastAPI (API Server)**

- Exposes RESTful endpoints under `/v1` prefix
- Handles file uploads and stores them in shared volume
- Enqueues transcription tasks to RabbitMQ
- Queries Redis for task status and results
- Returns job IDs for async task tracking

### 2. **RabbitMQ (Message Broker)**

- Receives task messages from FastAPI
- Queues tasks for worker processing
- Ensures reliable message delivery
- Provides management UI at `http://localhost:15672`

### 3. **Celery Workers**

- Consume tasks from RabbitMQ queue
- Execute long-running transcription jobs
- Update task progress in Redis
- Store final results in Redis
- Update job status in Supabase database
- Auto-scale by running multiple worker instances

### 4. **Redis (Result Backend)**

- Stores task states (PENDING, PROGRESS, SUCCESS, FAILURE)
- Caches intermediate progress updates
- Holds final transcription results
- Enables status polling from API

### 5. **Flower (Monitoring Dashboard)**

- Provides real-time task monitoring
- Shows worker status and performance
- Displays task history and statistics
- Accessible at `http://localhost:5555`

### 6. **WhisperX (Transcription Engine)**

- Runs inside Celery workers
- Four-stage pipeline:
  1.  **Load Audio**: Extract audio from video
  2.  **Transcribe**: Generate text with Whisper large-v2 model
  3.  **Align**: Add word-level timestamps
  4.  **Diarize**: Identify speakers (optional, requires HuggingFace token)

### 7. **Supabase (Database)**

- Stores job metadata and status
- Manages user authentication
- Provides real-time subscriptions (future feature)

## 📚 API Documentation

### Base URL

```
http://localhost:8000
```

### Interactive API Docs

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

### Endpoints

#### 1. Start Transcription

```http
POST /v1/transcribe
```

**Request:**

- Content-Type: `multipart/form-data`
- Body:
  - `file`: Video file (mp4, mov, avi, mkv, webm, flv, m4v)
  - `language`: (Optional) Language code (e.g., 'en', 'es', 'fr')

**Example:**

```bash
curl -X POST "http://localhost:8000/v1/transcribe" \
  -F "file=@video.mp4" \
  -F "language=en"
```

**Response:**

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "PENDING",
  "message": "Transcription task started successfully"
}
```

#### 2. Check Transcription Status

```http
GET /v1/transcribe/status/{job_id}
```

**Example:**

```bash
curl "http://localhost:8000/v1/transcribe/status/550e8400-e29b-41d4-a716-446655440000"
```

**Response (In Progress):**

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "PROGRESS",
  "result": null
}
```

**Response (Complete):**

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "SUCCESS",
  "result": {
    "job_id": "550e8400-e29b-41d4-a716-446655440000",
    "status": "COMPLETED",
    "language": "en",
    "segments": [
      {
        "start": 0.0,
        "end": 2.5,
        "text": "Hello, this is a test.",
        "words": [
          { "word": "Hello", "start": 0.0, "end": 0.5 },
          { "word": "this", "start": 0.6, "end": 0.8 },
          { "word": "is", "start": 0.9, "end": 1.0 },
          { "word": "a", "start": 1.1, "end": 1.2 },
          { "word": "test", "start": 1.3, "end": 2.5 }
        ],
        "speaker": "SPEAKER_00"
      }
    ],
    "message": "Transcription completed successfully"
  }
}
```

**Response (Failed):**

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "FAILED",
  "error": "Transcription failed: Invalid audio format"
}
```

## 🛠️ Development

### Development Mode

Docker Compose is configured for hot-reload in development:

```bash
docker compose up
```

Changes to files in `src/` will automatically reload the API server and workers.

### Running Tests

```bash
# Using uv
uv run pytest

# Using pip
pytest
```

### Code Formatting

```bash
# Using black
black src/

# Using ruff
ruff check src/
```

### Accessing Services

| Service                 | URL                        | Credentials                                  |
| ----------------------- | -------------------------- | -------------------------------------------- |
| **FastAPI**             | http://localhost:8000      | N/A                                          |
| **API Docs**            | http://localhost:8000/docs | N/A                                          |
| **Flower**              | http://localhost:5555      | N/A                                          |
| **RabbitMQ Management** | http://localhost:15672     | User: `customuser`<br>Pass: `custompassword` |
| **Redis**               | localhost:6379             | N/A                                          |

### Inspecting Redis Data

```bash
# Connect to Redis
docker compose exec redis redis-cli

# List all keys
KEYS *

# Get task result
GET celery-task-meta-<job_id>

# Monitor commands
MONITOR
```

## 🚢 Production Deployment

### Docker Compose Production

1. **Update environment variables** for production
2. **Disable hot-reload** in docker-compose.yml:

```yaml
# Change API command from:
command: uv run uvicorn src.api:app --host 0.0.0.0 --port 8000 --reload

# To:
command: uv run uvicorn src.api:app --host 0.0.0.0 --port 8000
```

3. **Start services:**

```bash
docker compose up -d
```

### Scaling Workers

Scale Celery workers horizontally:

```bash
docker compose up -d --scale worker=3
```

This runs 3 worker instances for parallel processing.

### Health Checks

All services include health checks:

```bash
docker compose ps
```

### Security Considerations

1. **Change default passwords** in `.env`
2. **Use secrets management** for API keys
3. **Enable HTTPS** with reverse proxy (nginx/Traefik)
4. **Restrict network access** to RabbitMQ and Redis
5. **Set up firewall rules**
6. **Use non-root user** (already configured in Dockerfile)

## 📊 Monitoring

### Flower Dashboard

Access at http://localhost:5555

**Features:**

- Real-time task monitoring
- Worker status and performance
- Task history and statistics
- Task success/failure rates
- Task execution time graphs

### RabbitMQ Management UI

Access at http://localhost:15672

**Features:**

- Queue monitoring
- Message rates
- Connection management
- Exchange and binding visualization

### Application Logs

```bash
# All services
docker compose logs -f

# Specific service
docker compose logs -f api
docker compose logs -f worker
docker compose logs -f rabbitmq
docker compose logs -f redis
```

## ❗ Troubleshooting

### Common Issues

#### 1. Health Check Failures

**Problem:** Services show unhealthy status

**Solution:**

```bash
# Check logs
docker compose logs rabbitmq
docker compose logs redis

# Restart unhealthy service
docker compose restart rabbitmq
```

#### 2. Worker Not Processing Tasks

**Problem:** Tasks stuck in PENDING state

**Solution:**

```bash
# Check worker logs
docker compose logs worker

# Restart worker
docker compose restart worker

# Verify RabbitMQ connection
docker compose exec rabbitmq rabbitmq-diagnostics ping
```

#### 3. Connection Refused Errors

**Problem:** Services cannot connect to RabbitMQ/Redis

**Solution:**

- Ensure all services are on the same Docker network
- Check `.env` has correct service hostnames (`rabbitmq`, `redis`, not `localhost`)
- Wait for health checks to pass before starting dependent services

#### 4. Out of Memory During Transcription

**Problem:** Worker crashes during large file processing

**Solution:**

- Reduce `--concurrency` in worker command
- Increase Docker memory limits
- Use smaller Whisper model (change `WHISPER_MODEL` in celery_worker.py)

#### 5. GPU Not Detected

**Problem:** WhisperX falling back to CPU

**Solution:**

- Install NVIDIA Container Toolkit
- Update docker-compose.yml to expose GPU:
  ```yaml
  worker:
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: 1
              capabilities: [gpu]
  ```

#### 6. File Upload Errors

**Problem:** Upload directory permission denied

**Solution:**

```bash
# Fix permissions
docker compose exec api chown -R appuser:appuser /app/uploads

# Or rebuild
docker compose down -v
docker compose up -d --build
```

### Getting Help

- **Check logs first**: `docker compose logs -f`
- **Verify environment**: Ensure all required env vars are set
- **Test individual services**: Check RabbitMQ, Redis independently
- **Review Flower dashboard**: Identify failing tasks

---

## 📝 License

This project is licensed under the GNU General Public License v3.0 - see the [LICENSE](LICENSE) file for details.

## 🤝 Contributing

[Add contributing guidelines here]

## 📧 Contact

[Add contact information here]
