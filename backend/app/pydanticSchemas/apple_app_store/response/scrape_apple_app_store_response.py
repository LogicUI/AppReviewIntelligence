"""Response payload models for Apple App Store scraping endpoints."""

from typing import Any

from pydantic import BaseModel

from app.pydanticSchemas.apple_app_store.exception import ScrapeAppleAppStoreException


class ScrapeAppleAppStoreCheckpointResponse(BaseModel):
    """Reduced checkpoint state exposed by status and scrape responses.

    Attributes:
        scan_index: Current index in internal scan term list.
        scan_terms_count: Total number of scan terms configured.
        seen_app_count: Total unique app IDs already discovered.
        seen_review_count: Total unique review IDs already stored.
        apps_with_review_cursor: Apps still holding page cursors.
        completed_app_count: Apps with fully exhausted review pagination.
        last_run_at: UTC timestamp of latest completed scrape cycle.
    """

    scan_index: int
    scan_terms_count: int
    seen_app_count: int
    seen_review_count: int
    apps_with_review_cursor: int
    completed_app_count: int
    last_run_at: str | None


class ScrapeAppleAppStoreReviewResponse(BaseModel):
    """One unique review returned to end users from the scrape run.

    Attributes:
        appId: App Store app identifier (numeric track ID as string).
        appName: Human-readable app name when available.
        review: Raw review payload from App Store scraper.
    """

    appId: str
    appName: str
    review: dict[str, Any]


class ScrapeAppleAppStoreResponse(BaseModel):
    """Output contract returned by `POST /v1/scrape-apple-app-store`.

    Attributes:
        status: High-level execution status string.
        reviews: Unique reviews collected during this run.
        reviews_count: Total number of items in `reviews`.
        errors: Non-fatal errors captured during search/review steps.
    """

    status: str
    reviews: list[ScrapeAppleAppStoreReviewResponse]
    reviews_count: int
    errors: list[ScrapeAppleAppStoreException]
