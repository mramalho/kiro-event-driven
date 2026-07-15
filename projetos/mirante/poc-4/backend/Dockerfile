# =============================================================================
# Backend — Multi-stage Dockerfile
# Base image: python:3.13-slim (Debian-based, small footprint)
#
# Stages:
#   builder  — installs Python dependencies into an isolated prefix
#   runtime  — lean final image; copies only the installed packages + source
#
# Security:
#   - Non-root user (appuser / UID 1001)
#   - Read-only root filesystem compatible (no writes at runtime)
#   - No build tools in the final image
#   - Pinned base image digest recommended for production (add @sha256:... )
# =============================================================================

# -----------------------------------------------------------------------------
# Stage 1 — builder
# Installs all Python dependencies into /install so they can be copied cleanly.
# -----------------------------------------------------------------------------
FROM python:3.13-slim AS builder

# Build-time arguments for image metadata
ARG IMAGE_TAG=local
ARG BUILD_DATE
ARG VCS_REF

# Install only the OS packages needed to compile any C extensions,
# then clean up in the same layer to keep the builder lean.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        gcc \
        libffi-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

# Copy dependency manifest first — Docker cache reuses this layer as long as
# requirements.txt has not changed.
COPY requirements.txt .

# Install dependencies into a custom prefix (/install) that will be copied
# to the runtime stage.  --no-cache-dir avoids storing the pip wheel cache
# inside the layer.
RUN pip install --no-cache-dir --upgrade pip==24.3.1 \
    && pip install --no-cache-dir --prefix=/install -r requirements.txt

# -----------------------------------------------------------------------------
# Stage 2 — runtime
# Minimal image that runs the application.
# -----------------------------------------------------------------------------
FROM python:3.13-slim AS runtime

# Re-declare build args so they are available in this stage.
ARG IMAGE_TAG=local
ARG BUILD_DATE
ARG VCS_REF
ARG IMAGE_NAME=backend

# ---- OCI / Docker image labels -----------------------------------------------
LABEL org.opencontainers.image.title="backend" \
      org.opencontainers.image.description="ECS Reference App — FastAPI backend" \
      org.opencontainers.image.version="${IMAGE_TAG}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.vendor="Petrobras System Team" \
      org.opencontainers.image.licenses="MIT"

# Prevents Python from writing .pyc files and enables unbuffered stdout/stderr
# (important for structured logging inside containers).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PATH="/install/bin:$PATH" \
    # Application defaults — all can be overridden at task/container level.
    APP_NAME=backend \
    ENVIRONMENT=production \
    LOG_LEVEL=INFO \
    HOST=0.0.0.0 \
    PORT=8000 \
    IMAGE_NAME="${IMAGE_NAME}" \
    IMAGE_TAG="${IMAGE_TAG}"

# Copy installed packages from builder stage.
COPY --from=builder /install /usr/local

# Create a non-root user and group (UID/GID 1001).
RUN groupadd --gid 1001 appgroup \
    && useradd --uid 1001 --gid appgroup --no-create-home --shell /sbin/nologin appuser

WORKDIR /app

# Copy application source code.
COPY --chown=appuser:appgroup app/ ./app/

# Drop to non-root user for all subsequent instructions and at runtime.
USER appuser

EXPOSE 8000

# ECS / ALB health check — mirrors the /api/health route.
# interval: how often ECS polls; timeout: max wait; retries: failures before
# the container is marked unhealthy; start_period: grace time after startup.
HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=10s \
    CMD python -c \
        "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health')" \
        || exit 1

# Start Uvicorn.  Workers=1 is intentional — ECS scales by adding tasks,
# not by adding workers inside a single container.
CMD ["uvicorn", "app.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--workers", "1", \
     "--log-level", "warning", \
     "--no-access-log"]
