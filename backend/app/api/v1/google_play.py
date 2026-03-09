"""Versioned API routes for Google Play scraping."""

from fastapi import APIRouter

from app.schemas.google_play.request import ScrapeGoogleAppStoreRequest
from app.schemas.google_play.response import (
    ScrapeGoogleAppStoreCheckpointResponse,
    ScrapeGoogleAppStoreResponse,
)
from app.services.google_play_service import get_checkpoint, run_scrape
from app.services.state_store import utc_now_iso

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


@router.post("/scrape-google-app-store", response_model=ScrapeGoogleAppStoreResponse)
async def scrape_google_app_store(req: ScrapeGoogleAppStoreRequest) -> ScrapeGoogleAppStoreResponse:
    """Run one resumable Google Play scrape cycle with checkpoint persistence.

    Args:
        req: Request payload controlling locale, discovery breadth, review page
            depth, and bounded async concurrency.

    Returns:
        ScrapeGoogleAppStoreResponse: Scrape result payload containing new entities discovered,
        updated checkpoint counters, output file references, and errors.
    """

    return await run_scrape(req)
