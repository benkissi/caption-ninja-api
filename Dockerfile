# syntax=docker/dockerfile:1

FROM python:3.11-slim

# Install system dependencies required by Playwright and FFmpeg
RUN apt-get update && apt-get install -y \
    ffmpeg \
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libdbus-1-3 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libasound2 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN useradd -m -u 1000 appuser

WORKDIR /app

# Copy dependency files
COPY pyproject.toml uv.lock ./

# Install dependencies using pip (convert from pyproject.toml)
RUN pip install -e .

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/app/.playwright-browsers

# Install Playwright browsers
RUN mkdir -p $PLAYWRIGHT_BROWSERS_PATH \
    && python -m playwright install chromium

# Copy application code
COPY . .

# Create required directories with correct permissions
RUN mkdir -p /app/uploads && chown -R appuser:appuser /app

# Switch to non-root user
USER appuser

# Symlink fallback cache
RUN mkdir -p /home/appuser/.cache && ln -s /app/.playwright-browsers /home/appuser/.cache/ms-playwright

# Expose API port
EXPOSE 8000

# Default command
CMD ["python", "-m", "uvicorn", "src.api:app", "--host", "0.0.0.0", "--port", "8000"]