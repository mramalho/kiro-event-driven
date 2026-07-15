"""
Structured JSON logging configuration using structlog.

All log records are emitted as JSON lines, making them suitable for
ingestion by CloudWatch Logs Insights, Datadog, etc.
"""

import logging
import sys

import structlog


def configure_logging(log_level: str = "INFO") -> None:
    """
    Configure structlog for JSON output.

    Must be called once at application startup before any log is emitted.
    """
    level = getattr(logging, log_level.upper(), logging.INFO)

    # Standard library root logger — captures uvicorn / httpx logs as well.
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=level,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
