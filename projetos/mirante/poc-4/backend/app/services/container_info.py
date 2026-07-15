"""
Container information service.

Collects runtime metadata about the current container from multiple sources:

  1. ECS Task Metadata Endpoint v4 (when running inside ECS)
     https://docs.aws.amazon.com/AmazonECS/latest/developerguide/task-metadata-endpoint-v4.html

  2. Standard environment variables injected by ECS / the platform.

  3. Python stdlib (hostname, platform, etc.).

All values that cannot be determined return the sentinel string
"Not Available" — fake / guessed values are never produced.
"""

import platform
import socket
from datetime import datetime, timezone
from typing import Any

import httpx
import structlog

from app.config import Settings

logger = structlog.get_logger(__name__)

# Sentinel used whenever a value is absent.
NOT_AVAILABLE = "Not Available"


class ContainerInfoService:
    """Gathers container and task runtime information."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def get_info(self) -> dict[str, Any]:
        """
        Return a dictionary with all available container metadata.

        The method never raises — any individual failure is caught and
        replaced with NOT_AVAILABLE so the endpoint always responds.
        """
        ecs_meta = await self._fetch_ecs_metadata()
        task_meta = await self._fetch_ecs_task_metadata()

        return {
            "application": self._settings.app_name,
            "hostname": self._get_hostname(),
            "container_id": self._extract_container_id(ecs_meta),
            "image": self._extract_image(ecs_meta),
            "image_tag": self._extract_image_tag(ecs_meta),
            "task_family": self._extract_task_family(task_meta),
            "cpu": self._extract_cpu(ecs_meta, task_meta),
            "memory": self._extract_memory(ecs_meta, task_meta),
            "availability_zone": self._extract_availability_zone(task_meta),
            "region": self._settings.aws_default_region or NOT_AVAILABLE,
            "execution_environment": self._extract_execution_environment(ecs_meta),
            "python_version": platform.python_version(),
            "current_time": datetime.now(tz=timezone.utc).isoformat(),
            "environment": self._settings.environment,
        }

    # ------------------------------------------------------------------
    # ECS Metadata Endpoint helpers
    # ------------------------------------------------------------------

    async def _fetch_ecs_metadata(self) -> dict[str, Any]:
        """
        Fetch container-level metadata from the ECS Task Metadata Endpoint v4.

        Endpoint: GET {ECS_CONTAINER_METADATA_URI_V4}
        Available only inside ECS tasks.
        """
        base_uri = self._settings.ecs_container_metadata_uri_v4
        if not base_uri:
            logger.debug("ECS_CONTAINER_METADATA_URI_V4 not set — skipping container metadata")
            return {}

        url = base_uri.rstrip("/")
        return await self._safe_get(url, "container metadata")

    async def _fetch_ecs_task_metadata(self) -> dict[str, Any]:
        """
        Fetch task-level metadata from the ECS Task Metadata Endpoint v4.

        Endpoint: GET {ECS_CONTAINER_METADATA_URI_V4}/task
        """
        base_uri = self._settings.ecs_container_metadata_uri_v4
        if not base_uri:
            logger.debug("ECS_CONTAINER_METADATA_URI_V4 not set — skipping task metadata")
            return {}

        url = f"{base_uri.rstrip('/')}/task"
        return await self._safe_get(url, "task metadata")

    async def _safe_get(self, url: str, label: str) -> dict[str, Any]:
        """Perform an HTTP GET and return parsed JSON, or {} on any error."""
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                response = await client.get(url)
                response.raise_for_status()
                return response.json()  # type: ignore[no-any-return]
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to fetch %s", label, error=str(exc))
            return {}

    # ------------------------------------------------------------------
    # Extraction helpers — each returns NOT_AVAILABLE on missing data
    # ------------------------------------------------------------------

    @staticmethod
    def _get_hostname() -> str:
        try:
            return socket.gethostname()
        except Exception:  # noqa: BLE001
            return NOT_AVAILABLE

    @staticmethod
    def _extract_container_id(meta: dict[str, Any]) -> str:
        """DockerId field from container metadata."""
        return meta.get("DockerId") or NOT_AVAILABLE

    def _extract_image(self, meta: dict[str, Any]) -> str:
        """
        Full image reference from ECS metadata, falling back to the
        IMAGE_NAME env var set at Docker build time.
        """
        image = meta.get("Image")
        if image:
            # Strip the tag portion so the image field shows only the name.
            return image.split(":")[0]
        return self._settings.image_name or NOT_AVAILABLE

    def _extract_image_tag(self, meta: dict[str, Any]) -> str:
        """
        Tag extracted from the ECS Image field, falling back to the
        IMAGE_TAG env var set at Docker build time.
        """
        image = meta.get("Image", "")
        if ":" in image:
            return image.split(":")[-1]
        return self._settings.image_tag or NOT_AVAILABLE

    @staticmethod
    def _extract_task_family(task_meta: dict[str, Any]) -> str:
        return task_meta.get("Family") or NOT_AVAILABLE

    @staticmethod
    def _extract_cpu(
        container_meta: dict[str, Any],
        task_meta: dict[str, Any],
    ) -> str:
        # Container-level CPU limit has priority; fall back to task-level.
        cpu = container_meta.get("Limits", {}).get("CPU")
        if cpu is None:
            cpu = task_meta.get("Limits", {}).get("CPU")
        return str(cpu) if cpu is not None else NOT_AVAILABLE

    @staticmethod
    def _extract_memory(
        container_meta: dict[str, Any],
        task_meta: dict[str, Any],
    ) -> str:
        mem = container_meta.get("Limits", {}).get("Memory")
        if mem is None:
            mem = task_meta.get("Limits", {}).get("Memory")
        return f"{mem} MB" if mem is not None else NOT_AVAILABLE

    @staticmethod
    def _extract_availability_zone(task_meta: dict[str, Any]) -> str:
        return task_meta.get("AvailabilityZone") or NOT_AVAILABLE

    @staticmethod
    def _extract_execution_environment(meta: dict[str, Any]) -> str:
        # "AWS_ECS_EC2" | "AWS_ECS_FARGATE" | "AWS_ECS_FARGATE_SPOT"
        return meta.get("Type") or NOT_AVAILABLE
