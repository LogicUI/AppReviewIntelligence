"""Request schemas for generic scraper scheduler endpoints."""

from typing import Any

from pydantic import BaseModel, Field


class StartScraperSchedulerRequest(BaseModel):
    """Generic scheduler start payload for any registered scraper provider.

    Attributes:
        interval_seconds: Fixed interval between scheduled scrape executions.
        scrape: Provider-specific scrape parameters used for each scheduled cycle.
    """

    interval_seconds: int = Field(default=300, ge=30, le=86400)
    scrape: dict[str, Any] = Field(default_factory=dict)
