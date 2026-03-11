"""Request schemas for Google Play scheduler control endpoints."""

from pydantic import BaseModel, Field

from app.schemas.google_play.request.scrape_google_app_store_request import ScrapeGoogleAppStoreRequest


class StartGooglePlaySchedulerRequest(BaseModel):
    """Input contract for starting the periodic scraper scheduler.

    Attributes:
        interval_seconds: Fixed interval between scheduled scrape executions.
        scrape: Scrape parameters used for each scheduled cycle.
    """

    interval_seconds: int = Field(default=300, ge=30, le=86400)
    scrape: ScrapeGoogleAppStoreRequest = Field(default_factory=ScrapeGoogleAppStoreRequest)

