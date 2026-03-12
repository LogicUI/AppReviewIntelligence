"""Generic scheduler endpoints for controlling any registered scraper provider."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from app.pydanticSchemas.scheduler import (
    SchedulerProvidersResponse,
    ScraperSchedulerResponse,
    StartScraperSchedulerRequest,
)
from app.services.shared.scheduler_registry_service import (
    get_scheduler_provider,
    list_scheduler_providers,
    normalize_scheduler_response,
)

router = APIRouter(prefix="/v1", tags=["scheduler"])


@router.get("/schedulers", response_model=SchedulerProvidersResponse)
async def scheduler_providers() -> SchedulerProvidersResponse:
    """List registered scraper providers supported by generic scheduler endpoints.

    Returns all available scheduler providers that can be controlled via the
    generic scheduler API, allowing unified management of different scrapers.

    Returns:
        SchedulerProvidersResponse: List of registered provider identifiers
        available for scheduler control.
    """

    return SchedulerProvidersResponse(providers=list_scheduler_providers())


@router.get("/schedulers/{provider}", response_model=ScraperSchedulerResponse)
async def scheduler_status(provider: str) -> ScraperSchedulerResponse:
    """Return scheduler status for one provider.

    Queries the specified provider's scheduler for current runtime state including
    active flag, interval configuration, job running status, and last run timestamps.

    Args:
        provider: Provider identifier (e.g., 'google-play', 'apple-app-store', 'reddit').

    Returns:
        ScraperSchedulerResponse: Current scheduler status for the specified provider.

    Raises:
        HTTPException: If provider identifier is not registered.
    """

    adapter = get_scheduler_provider(provider)
    if adapter is None:
        raise HTTPException(status_code=404, detail=f"Unknown scheduler provider '{provider}'.")

    native_response = adapter.status()
    return ScraperSchedulerResponse(
        **normalize_scheduler_response(provider=provider, response=native_response)
    )


@router.post("/schedulers/{provider}/start", response_model=ScraperSchedulerResponse)
async def scheduler_start(
    provider: str,
    req: StartScraperSchedulerRequest,
) -> ScraperSchedulerResponse:
    """Start periodic scheduler for one provider using provider-specific scrape payload.

    Replaces any existing scheduled job for the provider with new configuration.
    The scrape request will be executed repeatedly at the specified interval.

    Args:
        provider: Provider identifier (e.g., 'google-play', 'apple-app-store', 'reddit').
        req: Scheduler start request containing provider-specific scrape configuration
            and interval_seconds.

    Returns:
        ScraperSchedulerResponse: Updated scheduler status after starting periodic job.

    Raises:
        HTTPException: If provider identifier is not registered or scrape request
            validation fails (422).
    """

    adapter = get_scheduler_provider(provider)
    if adapter is None:
        raise HTTPException(status_code=404, detail=f"Unknown scheduler provider '{provider}'.")

    try:
        scrape_request = adapter.parse_scrape_request(req.scrape)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc

    native_response = adapter.start(scrape_request, req.interval_seconds)
    return ScraperSchedulerResponse(
        **normalize_scheduler_response(provider=provider, response=native_response)
    )


@router.post("/schedulers/{provider}/stop", response_model=ScraperSchedulerResponse)
async def scheduler_stop(provider: str) -> ScraperSchedulerResponse:
    """Stop periodic scheduler for one provider.

    Stops the scheduled job for the specified provider but preserves scheduler
    state for potential restart. Manual scrape endpoint remains functional.

    Args:
        provider: Provider identifier (e.g., 'google-play', 'apple-app-store', 'reddit').

    Returns:
        ScraperSchedulerResponse: Updated scheduler status after stop with active=False.

    Raises:
        HTTPException: If provider identifier is not registered.
    """

    adapter = get_scheduler_provider(provider)
    if adapter is None:
        raise HTTPException(status_code=404, detail=f"Unknown scheduler provider '{provider}'.")

    native_response = adapter.stop()
    return ScraperSchedulerResponse(
        **normalize_scheduler_response(provider=provider, response=native_response)
    )
