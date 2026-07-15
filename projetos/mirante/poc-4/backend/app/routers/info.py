"""
Container info router.

GET /api/info — returns runtime metadata about the container.
Data is gathered from the ECS Task Metadata Endpoint v4 when available,
otherwise from environment variables and Python stdlib.
"""

from typing import Any

import structlog
from fastapi import APIRouter, Depends, HTTPException, status

from app.config import Settings, get_settings
from app.services.container_info import ContainerInfoService

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/api", tags=["info"])


def get_container_info_service(
    settings: Settings = Depends(get_settings),
) -> ContainerInfoService:
    """FastAPI dependency — provides a ContainerInfoService instance."""
    return ContainerInfoService(settings)


@router.get(
    "/info",
    summary="Container information",
    description=(
        "Returns runtime metadata about the container: hostname, image, "
        "ECS task family, CPU/memory limits, region, AZ, and more."
    ),
)
async def info(
    service: ContainerInfoService = Depends(get_container_info_service),
) -> dict[str, Any]:
    """
    Container information endpoint.

    Collects data from:
    - ECS Task Metadata Endpoint v4 (when inside ECS)
    - Environment variables
    - Python stdlib
    """
    try:
        data = await service.get_info()
        logger.info("info endpoint called", hostname=data.get("hostname"))
        return data
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected error in /api/info", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve container information.",
        ) from exc
