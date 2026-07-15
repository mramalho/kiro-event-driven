"""
Application entry point.

Creates the FastAPI instance, registers middleware, includes routers,
and configures logging.  Uvicorn is started via the Dockerfile CMD or
the local `make run-backend` shortcut.
"""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.logging_config import configure_logging
from app.routers import health, info

settings = get_settings()

# Configure logging before anything else so every log record is structured.
configure_logging(settings.log_level)

logger = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Lifespan — startup / shutdown hooks
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:  # noqa: RUF029
    logger.info(
        "Application starting",
        app=settings.app_name,
        environment=settings.environment,
        version=settings.image_tag,
    )
    yield
    logger.info("Application shutting down", app=settings.app_name)


# ---------------------------------------------------------------------------
# FastAPI instance
# ---------------------------------------------------------------------------

app = FastAPI(
    title="Backend API",
    description="Reference backend for Amazon ECS — exposes health and container info endpoints.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

# CORS — in production, restrict origins to known frontend domains.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next: object) -> Response:
    """
    Inject security-related HTTP response headers on every response.
    These complement, but do not replace, ALB / CloudFront-level headers.
    """
    response: Response = await call_next(request)  # type: ignore[operator]
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.middleware("http")
async def log_requests(request: Request, call_next: object) -> Response:
    """Structured access log for every incoming request."""
    response: Response = await call_next(request)  # type: ignore[operator]
    logger.info(
        "request",
        method=request.method,
        path=request.url.path,
        status_code=response.status_code,
        client=request.client.host if request.client else "unknown",
    )
    return response


# ---------------------------------------------------------------------------
# Global exception handler — never leak internal stack traces to the client.
# ---------------------------------------------------------------------------


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled exception", path=request.url.path, error=str(exc))
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected error occurred. Please try again later."},
    )


# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------

app.include_router(health.router)
app.include_router(info.router)
