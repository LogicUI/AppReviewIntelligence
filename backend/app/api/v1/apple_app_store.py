"""Versioned API routes for Apple App Store scraping."""

from fastapi import APIRouter

from app.pydanticSchemas.apple_app_store.request import (
    ScrapeAppleAppStoreRequest,
)
from app.pydanticSchemas.apple_app_store.response import (
    ScrapeAppleAppStoreCheckpointResponse,
    ScrapeAppleAppStoreResponse,
)
from app.services.apple_app_store_service.apple_scrapper_service import run_scrape
from app.services.apple_app_store_service.checkpoint_service import (
    get_checkpoint,
    reset_checkpoint_summary,
)
from app.services.shared.time_utils import utc_now_iso

router = APIRouter(prefix="/v1", tags=["apple-app-store"])


@router.get("/apple-health")
async def health() -> dict[str, str]:
    """Return Apple App Store service heartbeat for monitoring/readiness checks.

    Returns:
        dict[str, str]: Status marker and current UTC timestamp.
    """

    return {"status": "ok", "time": utc_now_iso()}


@router.get(
    "/scrape-apple-app-store/checkpoint",
    response_model=ScrapeAppleAppStoreCheckpointResponse,
)
async def checkpoint() -> ScrapeAppleAppStoreCheckpointResponse:
    """Return persisted checkpoint counters for Apple App Store scraper progress visibility.

    Provides snapshot of current scraping position including scan index, discovered
    apps and reviews counts, pagination tracking, and completion status.

    Returns:
        ScrapeAppleAppStoreCheckpointResponse: Summary of scan index, term/app/review counts,
        apps with review cursors, completed apps, and last run timestamp.
    """

    return get_checkpoint()


@router.post(
    "/scrape-apple-app-store/checkpoint/reset",
    response_model=ScrapeAppleAppStoreCheckpointResponse,
)
async def checkpoint_reset() -> ScrapeAppleAppStoreCheckpointResponse:
    """Reset Apple App Store crawler checkpoint to initial state.

    Clears all checkpoint state including scan index, dedupe sets, and pagination
    cursors. Next scrape run will start from the beginning of the scan term list.

    Returns:
        ScrapeAppleAppStoreCheckpointResponse: Checkpoint summary after reset
        with all counters cleared to initial values.
    """

    return reset_checkpoint_summary()


@router.post(
    "/scrape-apple-app-store",
    response_model=ScrapeAppleAppStoreResponse,
)
async def scrape_apple_app_store(
    req: ScrapeAppleAppStoreRequest,
) -> ScrapeAppleAppStoreResponse:
    """Run resumable Apple App Store scrape cycles with checkpoint persistence.

    Orchestrates app discovery via iTunes Search API, review fetching via RSS feeds,
    quality filtering, and checkpoint updates. Supports targeted review counts for
    early termination and bounded concurrency for rate limit protection.

    Args:
        req: Request payload controlling locale, discovery breadth, review page
            depth, bounded async concurrency, and optional target review count.

    Returns:
        ScrapeAppleAppStoreResponse: Scrape result payload containing unique reviews
        captured in this run (up to target_reviews_count if specified) and non-fatal
        scrape errors encountered during execution.
    """

    return await run_scrape(req)
