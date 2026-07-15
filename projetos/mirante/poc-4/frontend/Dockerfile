# =============================================================================
# Frontend — Multi-stage Dockerfile
# Base image: nginx:alpine (minimal, ~7 MB)
#
# Stages:
#   static   — validates / copies static assets (extensible for build tools)
#   runtime  — lean Nginx image serving the static files
#
# Security:
#   - Non-root user (nginx, UID 101) — default in nginx:alpine
#   - Writable paths redirected to /tmp (compatible with read-only root FS)
#   - Server tokens disabled in nginx.conf
#   - Security headers applied in nginx.conf
# =============================================================================

# -----------------------------------------------------------------------------
# Stage 1 — static
# Placeholder stage: copies static sources and could run a linter/bundler.
# Having a dedicated stage makes it trivial to add tools later (e.g. esbuild).
# -----------------------------------------------------------------------------
FROM node:22-alpine AS static

WORKDIR /src

# Copy static assets
COPY html/ ./html/
COPY css/  ./css/
COPY js/   ./js/

# Validate that mandatory files exist — fail fast if the build is incomplete.
RUN test -f html/index.html \
    && test -f css/style.css \
    && test -f js/app.js \
    && echo "Static asset validation passed."

# -----------------------------------------------------------------------------
# Stage 2 — runtime
# Nginx Alpine serving the validated static files.
# -----------------------------------------------------------------------------
FROM nginx:1.27-alpine AS runtime

# Re-declare build args so they are available in this stage.
ARG IMAGE_TAG=local
ARG BUILD_DATE
ARG VCS_REF
ARG IMAGE_NAME=frontend

# ---- OCI / Docker image labels -----------------------------------------------
LABEL org.opencontainers.image.title="frontend" \
      org.opencontainers.image.description="ECS Reference App — Nginx frontend" \
      org.opencontainers.image.version="${IMAGE_TAG}" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.vendor="Petrobras System Team" \
      org.opencontainers.image.licenses="MIT"

# Runtime environment variables.
# These are expanded by envsubst inside the entrypoint / nginx.conf template.
ENV NGINX_PORT=8080 \
    BACKEND_HOST=backend \
    BACKEND_PORT=8000 \
    IMAGE_NAME="${IMAGE_NAME}" \
    IMAGE_TAG="${IMAGE_TAG}"

# Create writable directories in /tmp so Nginx can run without root or
# a writable root filesystem.
RUN mkdir -p /tmp/client_body /tmp/proxy /tmp/fastcgi /tmp/uwsgi /tmp/scgi \
    && chown -R nginx:nginx /tmp/client_body /tmp/proxy /tmp/fastcgi /tmp/uwsgi /tmp/scgi

# Copy Nginx configuration template.
# We use envsubst at container startup to inject BACKEND_HOST / BACKEND_PORT.
COPY --chown=nginx:nginx nginx.conf /etc/nginx/templates/nginx.conf.template

# Copy validated static files from the static stage.
COPY --from=static --chown=nginx:nginx /src/html/ /usr/share/nginx/html/
COPY --from=static --chown=nginx:nginx /src/css/  /usr/share/nginx/html/css/
COPY --from=static --chown=nginx:nginx /src/js/   /usr/share/nginx/html/js/

# Drop to non-root nginx user.
USER nginx

EXPOSE 8080

# Nginx's official images process /etc/nginx/templates/*.template with
# envsubst automatically before starting Nginx — no custom entrypoint needed.
# See: https://hub.docker.com/_/nginx ("Using environment variables in nginx")

# ECS / ALB health check against the Nginx /health endpoint.
HEALTHCHECK --interval=30s --timeout=5s --retries=3 --start-period=10s \
    CMD wget -qO- http://localhost:8080/health || exit 1
