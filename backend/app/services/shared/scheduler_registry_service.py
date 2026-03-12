"""Registry of schedulable scraper providers for generic scheduler endpoints."""

from __future__ import annotations

from typing import Any

from app.dataClasses.shared import SchedulerProviderAdapter
from app.services.shared.logger import get_logger

from app.pydanticSchemas.apple_app_store.request import ScrapeAppleAppStoreRequest
from app.pydanticSchemas.apple_app_store.response import AppleAppStoreSchedulerResponse
from app.pydanticSchemas.google_play.request import ScrapeGoogleAppStoreRequest
from app.pydanticSchemas.google_play.response import GooglePlaySchedulerResponse
from app.pydanticSchemas.reddit.request import ScrapeRedditRequest
from app.pydanticSchemas.reddit.response import RedditSchedulerResponse
from app.services.apple_app_store_service.apple_app_store_scheduler_service import (
    scheduler_shutdown as apple_scheduler_shutdown,
)
from app.services.apple_app_store_service.apple_app_store_scheduler_service import (
    scheduler_startup as apple_scheduler_startup,
)
from app.services.apple_app_store_service.apple_app_store_scheduler_service import (
    scheduler_status as apple_scheduler_status,
)
from app.services.apple_app_store_service.apple_app_store_scheduler_service import (
    start_scheduler as start_apple_scheduler,
)
from app.services.apple_app_store_service.apple_app_store_scheduler_service import (
    stop_scheduler as stop_apple_scheduler,
)
from app.services.google_play_service.google_play_scheduler_service import (
    scheduler_shutdown as google_scheduler_shutdown,
)
from app.services.google_play_service.google_play_scheduler_service import (
    scheduler_startup as google_scheduler_startup,
)
from app.services.google_play_service.google_play_scheduler_service import (
    scheduler_status as google_scheduler_status,
)
from app.services.google_play_service.google_play_scheduler_service import (
    start_scheduler as start_google_scheduler,
)
from app.services.google_play_service.google_play_scheduler_service import (
    stop_scheduler as stop_google_scheduler,
)
from app.services.reddit_service.reddit_scheduler_service import (
    scheduler_shutdown as reddit_scheduler_shutdown,
)
from app.services.reddit_service.reddit_scheduler_service import (
    scheduler_startup as reddit_scheduler_startup,
)
from app.services.reddit_service.reddit_scheduler_service import (
    scheduler_status as reddit_scheduler_status,
)
from app.services.reddit_service.reddit_scheduler_service import (
    start_scheduler as start_reddit_scheduler,
)
from app.services.reddit_service.reddit_scheduler_service import (
    stop_scheduler as stop_reddit_scheduler,
)

logger = get_logger(__name__)


def _parse_google_scrape(payload: dict[str, Any]) -> ScrapeGoogleAppStoreRequest:
    """Parse Google Play scrape request from generic dictionary payload.

    Args:
        payload: Generic dictionary containing scrape request parameters.

    Returns:
        ScrapeGoogleAppStoreRequest: Validated Google Play scrape request.
    """

    return ScrapeGoogleAppStoreRequest.model_validate(payload)


def _parse_apple_scrape(payload: dict[str, Any]) -> ScrapeAppleAppStoreRequest:
    """Parse Apple App Store scrape request from generic dictionary payload.

    Args:
        payload: Generic dictionary containing scrape request parameters.

    Returns:
        ScrapeAppleAppStoreRequest: Validated Apple App Store scrape request.
    """

    return ScrapeAppleAppStoreRequest.model_validate(payload)


def _parse_reddit_scrape(payload: dict[str, Any]) -> ScrapeRedditRequest:
    """Parse Reddit scrape request from generic dictionary payload.

    Args:
        payload: Generic dictionary containing scrape request parameters.

    Returns:
        ScrapeRedditRequest: Validated Reddit scrape request.
    """

    return ScrapeRedditRequest.model_validate(payload)


SCHEDULER_PROVIDERS: dict[str, SchedulerProviderAdapter] = {
    "google_play": SchedulerProviderAdapter(
        parse_scrape_request=_parse_google_scrape,
        start=start_google_scheduler,
        stop=stop_google_scheduler,
        status=google_scheduler_status,
        startup=google_scheduler_startup,
        shutdown=google_scheduler_shutdown,
    ),
    "apple_app_store": SchedulerProviderAdapter(
        parse_scrape_request=_parse_apple_scrape,
        start=start_apple_scheduler,
        stop=stop_apple_scheduler,
        status=apple_scheduler_status,
        startup=apple_scheduler_startup,
        shutdown=apple_scheduler_shutdown,
    ),
    "reddit": SchedulerProviderAdapter(
        parse_scrape_request=_parse_reddit_scrape,
        start=start_reddit_scheduler,
        stop=stop_reddit_scheduler,
        status=reddit_scheduler_status,
        startup=reddit_scheduler_startup,
        shutdown=reddit_scheduler_shutdown,
    ),
}


def list_scheduler_providers() -> list[str]:
    """Return sorted provider keys available for generic scheduler control.

    Returns:
        list[str]: Alphabetically sorted list of registered provider identifiers.
    """

    return sorted(SCHEDULER_PROVIDERS.keys())


def get_scheduler_provider(name: str) -> SchedulerProviderAdapter | None:
    """Lookup scheduler provider adapter by normalized provider key.

    Args:
        name: Provider identifier (case-insensitive, trimmed).

    Returns:
        SchedulerProviderAdapter | None: Adapter if found, otherwise `None`.
    """
    normalized_name = name.strip().lower()
    provider = SCHEDULER_PROVIDERS.get(normalized_name)

    if provider:
        logger.debug("Scheduler provider found", provider=normalized_name)
    else:
        logger.warning("Scheduler provider not found", requested_provider=normalized_name)

    return provider


def normalize_scheduler_response(
    provider: str,
    response: GooglePlaySchedulerResponse | AppleAppStoreSchedulerResponse | RedditSchedulerResponse,
) -> dict[str, Any]:
    """Convert provider-native scheduler response to generic API payload.

    Args:
        provider: Provider identifier for the response.
        response: Provider-specific scheduler response object.

    Returns:
        dict[str, Any]: Generic dictionary with standardized scheduler status fields.
    """

    return {
        "provider": provider,
        "status": response.status,
        "active": response.active,
        "interval_seconds": response.interval_seconds,
        "is_job_running": response.is_job_running,
        "last_run_started_at": response.last_run_started_at,
        "last_run_finished_at": response.last_run_finished_at,
        "last_error": response.last_error,
    }


def scheduler_startup_all() -> None:
    """Start all registered schedulers according to provider env configuration."""
    providers = list_scheduler_providers()

    logger.info(
        "Starting all registered schedulers",
        provider_count=len(providers),
        providers=providers,
    )

    for provider in providers:
        adapter = SCHEDULER_PROVIDERS[provider]
        try:
            adapter.startup()
            logger.debug("Scheduler startup complete", provider=provider)
        except Exception as exc:
            logger.error(
                "Failed to start scheduler",
                provider=provider,
                error_type=type(exc).__name__,
                error_message=str(exc),
                exc_info=True,
            )

    logger.info("All schedulers startup sequence completed")


def scheduler_shutdown_all() -> None:
    """Shutdown all registered schedulers gracefully."""
    providers = list_scheduler_providers()

    logger.info(
        "Shutting down all registered schedulers",
        provider_count=len(providers),
        providers=providers,
    )

    for provider in providers:
        adapter = SCHEDULER_PROVIDERS[provider]
        try:
            adapter.shutdown()
            logger.debug("Scheduler shutdown complete", provider=provider)
        except Exception as exc:
            logger.error(
                "Failed to shutdown scheduler",
                provider=provider,
                error_type=type(exc).__name__,
                error_message=str(exc),
                exc_info=True,
            )

    logger.info("All schedulers shutdown sequence completed")
