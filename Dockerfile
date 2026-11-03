# ============================================================
# GlobalChatbot Dockerfile
# Hardened Multi-Stage Build:
#   1. Node stage: compiles React frontend SPA with Vite
#   2. Python builder stage: installs pinned pip wheels
#   3. Python runtime stage: rootless, minimal attack surface
# ============================================================

# --- Stage 1: Build Frontend SPA ---
FROM node:20-alpine AS frontend-builder

WORKDIR /app/frontend

COPY frontend/package*.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# --- Stage 2: Build Python Dependencies ---
FROM python:3.9-slim AS backend-builder

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# --- Stage 3: Hardened Non-Root Runtime ---
FROM python:3.9-slim AS runtime

WORKDIR /app

# Create unprivileged system user
RUN groupadd -g 1000 appgroup && \
    useradd -u 1000 -g appgroup -s /bin/bash -m appuser

# Copy installed Python packages from builder
COPY --from=backend-builder /install /usr/local

# Copy application source code
COPY --chown=appuser:appgroup . /app

# Copy built frontend from frontend-builder stage into /app/frontend/dist
COPY --from=frontend-builder --chown=appuser:appgroup /app/frontend/dist /app/frontend/dist

# Ensure writable directories for sqlite / temporary uploads
RUN mkdir -p /app/knowledge && chown -R appuser:appgroup /app/knowledge /app

# Switch to non-root user
USER appuser

# Expose API port
EXPOSE 8000

# Health check (unauthenticated public health endpoint)
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

# Launch production server
CMD ["python", "main.py"]
