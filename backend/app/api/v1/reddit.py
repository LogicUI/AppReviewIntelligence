"""Versioned API routes for Reddit scraping."""

from fastapi import APIRouter

from app.pydanticSchemas.reddit.request import ScrapeRedditRequest
from app.pydanticSchemas.reddit.response import (
    ScrapeRedditCheckpointResponse,
    ScrapeRedditResponse,
)
from app.services.reddit_service.checkpoint_service import (
    get_checkpoint,
    reset_checkpoint_summary,
)
from app.services.reddit_service.scrapper_service import run_scrape
from app.services.shared.time_utils import utc_now_iso

router = APIRouter(prefix="/v1", tags=["reddit"])


@router.get("/reddit-health")
async def health() -> dict[str, str]:
    return {"status": "ok", "time": utc_now_iso()}


@router.get("/scrape-reddit/checkpoint", response_model=ScrapeRedditCheckpointResponse)
async def checkpoint() -> ScrapeRedditCheckpointResponse:
    return get_checkpoint()


@router.post("/scrape-reddit/checkpoint/reset", response_model=ScrapeRedditCheckpointResponse)
async def checkpoint_reset() -> ScrapeRedditCheckpointResponse:
    return reset_checkpoint_summary()


@router.post("/scrape-reddit", response_model=ScrapeRedditResponse)
async def scrape_reddit(req: ScrapeRedditRequest) -> ScrapeRedditResponse:
    return await run_scrape(req)
