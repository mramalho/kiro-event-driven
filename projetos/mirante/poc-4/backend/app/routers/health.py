"""
Health check router.

GET /api/health — used by ECS health checks and load balancer target groups.
Must respond quickly with a 200 status while the process is alive.
"""

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/api", tags=["health"])


class HealthResponse(BaseModel):
    status: str


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Health check",
    description="Returns HTTP 200 with status UP when the service is running.",
)
async def health() -> HealthResponse:
    """Liveness probe endpoint consumed by ECS and the ALB target group."""
    return HealthResponse(status="UP")
