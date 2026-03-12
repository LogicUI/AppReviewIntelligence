"""Shared UTC timestamp helpers for scraper services."""

from __future__ import annotations

from datetime import UTC, datetime

from app.services.shared.logger import get_logger

logger = get_logger(__name__)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format.

    Returns:
        str: Current UTC datetime in ISO-8601 format (for example
        `2025-01-15T12:34:56.789123+00:00`).
    """
    try:
        result = datetime.now(UTC).isoformat()
        logger.debug("Generated UTC timestamp", timestamp=result)
        return result
    except Exception as exc:
        logger.error("Failed to generate UTC timestamp", error=str(exc), exc_info=True)
        # Fallback to a simple format if datetime.now() fails
        return datetime.utcnow().isoformat() + "+00:00"
