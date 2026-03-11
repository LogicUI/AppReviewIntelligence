"""Versioned API routes for Google Play scraping."""

from fastapi import APIRouter

from app.schemas.google_play.request import ScrapeGoogleAppStoreRequest, StartGooglePlaySchedulerRequest
from app.schemas.google_play.response import (
    GooglePlaySchedulerResponse,
    ScrapeGoogleAppStoreCheckpointResponse,
    ScrapeGoogleAppStoreResponse,
)
from app.services.google_play_service import (
    get_checkpoint,
    reset_checkpoint_summary,
    run_scrape,
    scheduler_status,
    start_scheduler,
    stop_scheduler,
)
from app.services.google_play_service.time_utils import utc_now_iso

router = APIRouter(prefix="/v1", tags=["google-play"])


@router.get("/health")
async def health() -> dict[str, str]:
    """Return service heartbeat for monitoring/readiness checks.

    Returns:
        dict[str, str]: Status marker and current UTC timestamp.
    """

    return {"status": "ok", "time": utc_now_iso()}


@router.get("/scrape-google-app-store/checkpoint", response_model=ScrapeGoogleAppStoreCheckpointResponse)
async def checkpoint() -> ScrapeGoogleAppStoreCheckpointResponse:
    """Return persisted checkpoint counters for scraper progress visibility.

    Returns:
        ScrapeGoogleAppStoreCheckpointResponse: Summary of query cursor, app/review dedupe counts,
        app pagination cursor count, completed apps, and last run timestamp.
    """

    return get_checkpoint()


@router.post("/scrape-google-app-store/checkpoint/reset", response_model=ScrapeGoogleAppStoreCheckpointResponse)
async def checkpoint_reset() -> ScrapeGoogleAppStoreCheckpointResponse:
    """Reset crawler checkpoint so the next run starts from the beginning."""

    return reset_checkpoint_summary()


@router.post("/scrape-google-app-store", response_model=ScrapeGoogleAppStoreResponse)
async def scrape_google_app_store(req: ScrapeGoogleAppStoreRequest) -> ScrapeGoogleAppStoreResponse:
    """Run resumable Google Play scrape cycles with checkpoint persistence.

    Args:
        req: Request payload controlling locale, discovery breadth, review page
            depth, bounded async concurrency, and optional target review count.

    Returns:
        ScrapeGoogleAppStoreResponse: Scrape result payload containing unique reviews
        captured in this run and non-fatal scrape errors.
    """

    return await run_scrape(req)


@router.get("/scrape-google-app-store/scheduler", response_model=GooglePlaySchedulerResponse)
async def scrape_google_app_store_scheduler_status() -> GooglePlaySchedulerResponse:
    """Return current scheduler status for periodic scraping."""

    return scheduler_status()


@router.post("/scrape-google-app-store/scheduler/start", response_model=GooglePlaySchedulerResponse)
async def scrape_google_app_store_scheduler_start(
    req: StartGooglePlaySchedulerRequest,
) -> GooglePlaySchedulerResponse:
    """Start periodic scraping with configurable interval and scrape payload."""

    return start_scheduler(req.scrape, req.interval_seconds)


@router.post("/scrape-google-app-store/scheduler/stop", response_model=GooglePlaySchedulerResponse)
async def scrape_google_app_store_scheduler_stop() -> GooglePlaySchedulerResponse:
    """Stop periodic scraping while leaving manual endpoint available."""

    return stop_scheduler()
