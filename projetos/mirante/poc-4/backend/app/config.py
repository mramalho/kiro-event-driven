"""
Application configuration loaded exclusively from environment variables.

All secrets and environment-specific values must be injected via env vars —
never hardcoded in source.
"""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Central settings object.  Values are resolved in this order:
      1. Environment variables (case-insensitive)
      2. .env file (only in local / development)
      3. Default values defined here
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # -------------------------------------------------------------------
    # Application
    # -------------------------------------------------------------------
    app_name: str = "backend"
    environment: str = "development"
    log_level: str = "INFO"

    # -------------------------------------------------------------------
    # Server
    # -------------------------------------------------------------------
    host: str = "0.0.0.0"  # noqa: S104  (bind to all interfaces inside container)
    port: int = 8000

    # -------------------------------------------------------------------
    # Image metadata (injected at build time via Docker --build-arg / ENV)
    # -------------------------------------------------------------------
    image_name: str = "Not Available"
    image_tag: str = "Not Available"

    # -------------------------------------------------------------------
    # AWS / ECS (populated automatically by ECS task runtime)
    # -------------------------------------------------------------------
    # ECS Task Metadata Endpoint v4 — set automatically by ECS
    ecs_container_metadata_uri_v4: str = ""

    # AWS region — set by ECS or manually for local development
    aws_default_region: str = "Not Available"

    # -------------------------------------------------------------------
    # LocalStack (local development only)
    # -------------------------------------------------------------------
    aws_endpoint_url: str = ""


def get_settings() -> Settings:
    """Return a cached Settings instance (instantiated once per process)."""
    return _settings


# Module-level singleton — cheap to create, safe to reuse.
_settings = Settings()
