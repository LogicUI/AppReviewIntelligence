"""Centralized logging configuration and utilities for the application."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

from loguru import logger

from app.config import LOG_LEVEL, LOG_FORMAT


def configure_logging() -> None:
    """Configure Loguru logger with appropriate handlers based on environment.

    Sets up console logging with colored output for development and
    structured JSON logging for production. Configures file rotation
    for persistent log storage.

    The configuration uses:
    - DEBUG level for development environments
    - INFO level for production
    - Colored console output in development
    - JSON serialization in production
    - Daily log rotation with compression
    """
    # Remove default handler
    logger.remove()

    # Determine if we're in development mode
    is_dev = LOG_LEVEL.lower() == "debug" or LOG_LEVEL.lower() == "development"

    if is_dev:
        # Development: Colored console output
        logger.add(
            sys.stdout,
            format=(
                "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
                "<level>{level: <8}</level> | "
                "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
                "<level>{message}</level>"
            ),
            level=LOG_LEVEL.upper(),
            colorize=True,
        )
    else:
        # Production: Structured JSON output
        logger.add(
            sys.stdout,
            format="{message}",  # Message will be pre-serialized JSON
            level=LOG_LEVEL.upper(),
            serialize=True,  # Automatically serialize to JSON
        )

    # Add file logging for both dev and production
    log_dir = Path("/var/log/app-intelligence")

    # Try to create log directory, fall back to local directory if it fails
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        use_log_dir = True
    except (OSError, PermissionError):
        # Fall back to local data directory
        from app.config import DATA_DIR
        log_dir = DATA_DIR / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        use_log_dir = False

    # Main application log (all levels)
    logger.add(
        log_dir / "app.log",
        rotation="00:00",  # Daily rotation at midnight
        retention="30 days",
        compression="zip",
        level=LOG_LEVEL.upper(),
        serialize=True,  # JSON format
        backtrace=True,
        diagnose=True,
    )

    # Error-specific log (ERROR and CRITICAL only)
    logger.add(
        log_dir / "errors.log",
        rotation="00:00",
        retention="90 days",  # Keep errors longer
        compression="zip",
        level="ERROR",
        serialize=True,
        backtrace=True,
        diagnose=True,
    )

    logger.info(
        "Logging configured",
        log_level=LOG_LEVEL,
        environment="development" if is_dev else "production",
        log_directory=str(log_dir),
        console_format="colored" if is_dev else "json",
    )


def get_logger(service_name: str):
    """Get a logger with service name bound as context.

    This creates a logger wrapper that automatically includes the service name
    in all log messages, making it easy to filter and analyze logs by service.

    Args:
        service_name: Name of the service (e.g., 'google_play', 'apple_app_store')

    Returns:
        A logger with service name bound as extra context.

    Example:
        >>> logger = get_logger("google_play")
        >>> logger.info("Processing app", app_id="com.example.app")
        # Log output will include "service": "google_play"
    """
    return logger.bind(service=service_name)


def log_with_context(
    level: str,
    message: str,
    **context: Any,
) -> None:
    """Log a message with additional structured context.

    Helper function for logging with extra context data. This is particularly
    useful for logging complex operations where you want to include multiple
    fields in a single log message.

    Args:
        level: Log level (debug, info, warning, error, critical)
        message: Human-readable log message
        **context: Additional key-value pairs to include in the log

    Example:
        >>> log_with_context(
        ...     "info",
        ...     "Scrape completed",
        ...     apps_processed=10,
        ...     reviews_collected=250,
        ...     duration_seconds=45.2,
        ... )
    """
    log_method = getattr(logger, level.lower(), logger.info)
    log_method(message, **context)


class LoggedOperation:
    """Context manager for logging operation start and end.

    Automatically logs when an operation starts and completes, including
    duration tracking. Logs errors if the operation fails.

    Args:
        operation_name: Name of the operation for logging
        log_level: Level for start/completion logs (default: info)
        log_args: Whether to log function arguments (default: False)

    Example:
        >>> with LoggedOperation("fetch_reviews", app_id="com.example.app"):
        ...     fetch_reviews()
        # Logs: "Starting fetch_reviews", "Completed fetch_reviews"
    """

    def __init__(
        self,
        operation_name: str,
        **extra_context: Any,
    ):
        self.operation_name = operation_name
        self.extra_context = extra_context
        self._start_time = None

    def __enter__(self):
        self._start_time = time.time()
        logger.debug(
            "Starting operation",
            operation=self.operation_name,
            **self.extra_context,
        )
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        duration = time.time() - self._start_time if self._start_time else 0

        if exc_type is not None:
            logger.error(
                "Operation failed",
                operation=self.operation_name,
                duration_seconds=duration,
                error_type=exc_type.__name__,
                error_message=str(exc_val),
                **self.extra_context,
            )
        else:
            logger.info(
                "Operation completed",
                operation=self.operation_name,
                duration_seconds=duration,
                **self.extra_context,
            )
        return False