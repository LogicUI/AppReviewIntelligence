"""Request payload models for Google Play scraping endpoints."""

from pydantic import BaseModel, Field


class ScrapeGoogleAppStoreRequest(BaseModel):
    """Input contract for running one resumable Google Play scrape cycle.

    Attributes:
        country: Play Store country code used for app/review retrieval.
        lang: Language code for localized app and review responses.
        scan_terms_per_run: Number of internal scan terms to process per call.
        apps_per_term: Maximum apps discovered from each scan term.
        review_batch_size: Number of reviews requested per page call.
        review_pages_per_app: Number of pages to advance for each app per run.
        max_concurrency: Max concurrent app review tasks in async gather.
        sort: Review ordering strategy (`NEWEST`, `RATING`, etc. from scraper).
    """

    country: str = "us"
    lang: str = "en"
    scan_terms_per_run: int = Field(default=3, ge=1, le=50)
    apps_per_term: int = Field(default=25, ge=1, le=250)
    review_batch_size: int = Field(default=100, ge=1, le=200)
    review_pages_per_app: int = Field(default=1, ge=1, le=20)
    max_concurrency: int = Field(default=5, ge=1, le=20)
    sort: str = Field(default="NEWEST")
