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
- **Optimized Video Rendering**: High-performance caption overlay using Playwright video recording and FFmpeg composition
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
    Celery Worker->>Playwright: Record caption animation video
    Celery Worker->>FFmpeg: Overlay caption video onto original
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
│   │       ├── todos/            # Todo feature module (example)
│   │       │   ├── controller.py # Route handlers
│   │       │   ├── service.py    # Business logic
│   │       │   └── models.py     # Database models
│   │       ├── transcription/    # Transcription feature module
│   │       │   └── controller.py # Transcription endpoints
│   │       └── export/           # Video export feature module
│   │           ├── __init__.py
│   │           └── controller.py # Export endpoints (SSE streaming)
│   │
│   ├── schemas/                  # Pydantic schemas
│   │   ├── __init__.py
│   │   ├── post.py               # Generic schemas
│   │   ├── transcription.py      # Transcription request/response
│   │   └── export.py             # Export request/response
│   │
│   └── services/                 # Business logic services
│       ├── __init__.py
│       ├── video_renderer.py     # Video rendering with Playwright + FFmpeg
│       └── caption_template.html # Vue.js caption template
│
├── rabbitmq/                     # RabbitMQ configuration
│   └── Dockerfile                # Custom RabbitMQ image
│
├── Dockerfile                    # API & Worker container image
├── docker-compose.yml            # Multi-container orchestration
├── pyproject.toml                # Project dependencies
├── uv.lock                       # Locked dependencies
├── main.py                       # Local development entry point
├── .env                          # Environment variables (gitignored)
├── .env.example                  # Example environment configuration
├── .erlang.cookie                # RabbitMQ cookie
├── .gitignore                    # Git ignore rules
└── README.md                     # This file
```

### Key Directories

- **`src/routes/v1/`**: All API endpoints are versioned under `/v1` for future compatibility
  - **`transcription/`**: Video transcription with WhisperX
  - **`export/`**: Video export with animated captions (with SSE streaming support)
  - **`todos/`**: Example CRUD implementation
- **`src/services/`**: Business logic services including video rendering
- **`src/entities/`**: Database models and ORM definitions
- **`src/schemas/`**: Request/response validation schemas using Pydantic
- **`src/celery_worker.py`**: Contains all Celery task definitions including `transcribe_video` and `export_video_with_captions`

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
RABBITMQ_ERLANG_COOKIE=your_random_cookie_here_change_in_production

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

**Security Note:** For production, generate a strong random value for `RABBITMQ_ERLANG_COOKIE`:

```bash
openssl rand -base64 32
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

### 7. **Video Rendering Engine**

- **Playwright**: Renders the Vue.js caption template and records it as a transparent video (MOV/PNG)
- **FFmpeg**: Composites the caption video onto the original video with proper positioning and transparency
- **Optimization**: Uses a single-pass overlay approach for maximum performance (minutes vs hours)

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

### Caption Settings

When exporting videos with captions, you can customize the appearance using the following settings:

| Setting           | Type   | Default                 | Description                                    |
| ----------------- | ------ | ----------------------- | ---------------------------------------------- |
| `bubbleColor`     | string | `rgba(244,176,0,.85)`   | Background color of the caption bubble         |
| `textColorActive` | string | `#ffffff`               | Color of the currently active/highlighted word |
| `textColorIdle`   | string | `rgba(255,255,255,0.4)` | Color of inactive words                        |
| `bottomOffset`    | number | `50`                    | Distance from bottom of video in pixels        |

**Example:**

```json
{
  "caption_settings": {
    "bubbleColor": "rgba(0, 123, 255, 0.9)",
    "textColorActive": "#FFD700",
    "textColorIdle": "rgba(255, 215, 0, 0.3)",
    "bottomOffset": 100
  }
}
```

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

#### 3. Start Video Export

```http
POST /v1/export/{job_id}
```

**Description:** Start video export with animated captions for a transcribed video.

**Request:**

- Content-Type: `application/json`
- Body (optional):
  ```json
  {
    "caption_settings": {
      "bubbleColor": "rgba(244,176,0,.85)",
      "textColorActive": "#ffffff",
      "textColorIdle": "rgba(255,255,255,0.4)",
      "bottomOffset": 50
    }
  }
  ```

**Example:**

```bash
# Start export with default settings
curl -X POST "http://localhost:8000/v1/export/550e8400-e29b-41d4-a716-446655440000"

# Start export with custom caption settings
curl -X POST "http://localhost:8000/v1/export/550e8400-e29b-41d4-a716-446655440000" \
  -H "Content-Type: application/json" \
  -d '{
    "caption_settings": {
      "bubbleColor": "rgba(0,123,255,.85)",
      "bottomOffset": 100
    }
  }'
```

**Response:**

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "PENDING",
  "message": "Export task started successfully"
}
```

#### 4. Check Export Status

```http
GET /v1/export/status/{job_id}
```

**Example:**

```bash
curl "http://localhost:8000/v1/export/status/550e8400-e29b-41d4-a716-446655440000"
```

**Response (In Progress):**

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "PROGRESS",
  "step": "Rendering video with captions",
  "progress": 70
}
```

**Response (Complete):**

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "SUCCESS",
  "output_video_url": "https://your-supabase-url.co/storage/v1/object/public/exported-videos/...",
  "progress": 100
}
```

**Response (Failed):**

```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "FAILED",
  "error": "Export failed: SoftTimeLimitExceeded()"
}
```

#### 5. Stream Export Progress (SSE)

```http
GET /v1/export/stream/{job_id}
```

**Description:** Stream real-time export progress updates using Server-Sent Events (SSE).

**Example:**

```bash
curl -N "http://localhost:8000/v1/export/stream/550e8400-e29b-41d4-a716-446655440000"
```

**Response (Stream):**

```
event: progress
data: {"job_id":"550e8400-e29b-41d4-a716-446655440000","status":"PROGRESS","progress":30,"step":"Generating caption video"}

event: progress
data: {"job_id":"550e8400-e29b-41d4-a716-446655440000","status":"PROGRESS","progress":70,"step":"Compositing captions onto video"}

event: complete
data: {"job_id":"550e8400-e29b-41d4-a716-446655440000","status":"SUCCESS","progress":100,"output_video_url":"https://..."}
```

**JavaScript Example:**

```javascript
const eventSource = new EventSource(
  "http://localhost:8000/v1/export/stream/550e8400-e29b-41d4-a716-446655440000"
);

eventSource.addEventListener("progress", (event) => {
  const data = JSON.parse(event.data);
  console.log(`Progress: ${data.progress}% - ${data.step}`);
});

eventSource.addEventListener("complete", (event) => {
  const data = JSON.parse(event.data);
  console.log("Export complete!", data.output_video_url);
  eventSource.close();
});

eventSource.addEventListener("error", (event) => {
  const data = JSON.parse(event.data);
  console.error("Export failed:", data.error);
  eventSource.close();
});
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
command: uvicorn src.api:app --host 0.0.0.0 --port 8000 --reload

# To:
command: uvicorn src.api:app --host 0.0.0.0 --port 8000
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

#### 7. Video Rendering Issues

**Problem:** Captions not appearing or rendering fails

**Solution:**

- Ensure `PLAYWRIGHT_BROWSERS_PATH` is correctly set in Dockerfile
- Check worker logs for "Vue loaded" and ".animated-captions element found" messages
- Verify the intermediate `captions.mov` file is being generated with transparency
- Ensure the worker has enough memory for Playwright and FFmpeg processes

### Getting Help

- **Check logs first**: `docker compose logs -f`
- **Verify environment**: Ensure all required env vars are set
- **Test individual services**: Check RabbitMQ, Redis independently
- **Review Flower dashboard**: Identify failing tasks

---

## 📝 License

This project is licensed under the GNU General Public License v3.0 - see the [LICENSE](LICENSE) file for details.

## 🤝 Contributing

We welcome contributions to Caption Ninja API! Whether you're fixing bugs, adding features, or improving documentation, your help is appreciated.

### How to Contribute

1. **Clone the Repository**

   ```bash
   git clone https://github.com/yourusername/caption-ninja-api.git
   cd caption-ninja-api
   ```

2. **Create a Feature Branch**

   ```bash
   git checkout -b feature/your-feature-name
   # or
   git checkout -b fix/your-bug-fix
   ```

3. **Set Up Development Environment**

   ```bash
   # Copy environment file
   cp .env.example .env

   # Install dependencies
   pip install -e .

   # Start services
   docker compose up -d
   ```

4. **Make Your Changes**

   - Write clean, readable code
   - Follow existing code style and patterns
   - Add tests for new features
   - Update documentation as needed

5. **Test Your Changes**

   ```bash
   # Run tests
   pytest

   # Check code formatting
   black src/ --check
   ruff check src/

   # Test in Docker
   docker compose up --build
   ```

6. **Commit Your Changes**

   ```bash
   git add .
   git commit -m "feat: add new caption animation style"
   # or
   git commit -m "fix: resolve timeout issue in video rendering"
   ```

   **Commit Message Format:**

   - `feat:` New feature
   - `fix:` Bug fix
   - `docs:` Documentation changes
   - `style:` Code style changes (formatting, etc.)
   - `refactor:` Code refactoring
   - `test:` Adding or updating tests
   - `chore:` Maintenance tasks

7. **Push to Your Fork**

   ```bash
   git push origin feature/your-feature-name
   ```

8. **Submit a Pull Request**
   - Go to the original repository on GitHub
   - Click "New Pull Request"
   - Select your fork and branch
   - Fill in the PR template with:
     - Description of changes
     - Related issue number (if applicable)
     - Screenshots/videos (if UI changes)
     - Testing steps

### Development Guidelines

#### Code Style

- Follow **PEP 8** for Python code
- Use **type hints** for function parameters and return values
- Write **docstrings** for classes and functions
- Keep functions focused and small (single responsibility)
- Use meaningful variable and function names

#### Project Structure

- Place new API endpoints in `src/routes/v1/`
- Create new services in `src/services/`
- Define schemas in `src/schemas/`
- Add Celery tasks in `src/celery_worker.py`

#### Testing

- Write unit tests for new functions
- Add integration tests for API endpoints
- Ensure all tests pass before submitting PR
- Aim for >80% code coverage

#### Documentation

- Update README.md for new features
- Add docstrings to new functions
- Update API examples if endpoints change
- Add comments for complex logic

### Reporting Issues

Found a bug or have a feature request? Please open an issue:

1. **Search Existing Issues**: Check if it's already reported
2. **Use Issue Templates**: Fill in the provided template
3. **Be Specific**: Include:
   - Steps to reproduce
   - Expected vs actual behavior
   - Error messages and logs
   - Environment details (OS, Docker version, etc.)
   - Screenshots or videos if applicable

### Code of Conduct

- **Be respectful** and inclusive
- **Be collaborative** and helpful
- **Be patient** with newcomers
- **Focus on constructive** feedback
- **Respect differing** opinions and experiences

### Getting Help

- **Questions?** Open a [Discussion](https://github.com/yourusername/caption-ninja-api/discussions)
- **Bugs?** Open an [Issue](https://github.com/yourusername/caption-ninja-api/issues)
- **Want to chat?** Reach out on [LinkedIn](https://www.linkedin.com/in/benkissi/)

### Recognition

Contributors will be recognized in:

- The README contributors section
- GitHub's contributor graph
- Release notes for significant contributions

Thank you for contributing to Caption Ninja API! 🎉

## 👥 Contributors

This project exists thanks to all the people who contribute.

<a href="https://github.com/benkissi">
  <img src="https://github.com/benkissi.png" width="60px" alt="benkissi" style="border-radius: 50%;" />
</a>

- **[Ben Kissi](https://github.com/benkissi)** - Creator & Maintainer

## 📧 Contact

[Linkedin - benkissi](https://www.linkedin.com/in/benkissi/)
