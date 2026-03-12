"""Request payload models for Apple App Store scraping endpoints."""

from pydantic import BaseModel, Field


class ScrapeAppleAppStoreRequest(BaseModel):
    """Input contract for running one resumable Apple App Store scrape cycle.

    Attributes:
        country: App Store country code used for app/review retrieval.
        lang: Language code for localized app and review responses.
        scan_terms_per_run: Number of internal scan terms to process per call.
        apps_per_term: Maximum apps discovered from each scan term.
        review_batch_size: Number of reviews requested per page call.
        review_pages_per_app: Number of pages to advance for each app per run.
        max_concurrency: Max concurrent app review tasks in async gather.
        sort: Review ordering strategy (`MOST_RECENT`, `MOST_HELPFUL`, etc.).
        target_reviews_count: Optional minimum number of unique reviews to
            collect before ending this API run.
        max_run_cycles: Maximum internal scrape cycles executed in one API run.
            Used as a safety cap when `target_reviews_count` is set.
        discovery_terms: Optional custom discovery terms used instead of
            checkpoint scan terms for this API run.
        exclude_app_ids: Optional exact app IDs to exclude from discovery.
        exclude_app_name_keywords: Optional case-insensitive app-name keywords
            used to exclude discovered apps.
    """

    country: str = "us"
    lang: str = "en"
    scan_terms_per_run: int = Field(default=3, ge=1, le=50)
    apps_per_term: int = Field(default=25, ge=1, le=250)
    review_batch_size: int = Field(default=50, ge=1, le=200)
    review_pages_per_app: int = Field(default=1, ge=1, le=20)
    max_concurrency: int = Field(default=5, ge=1, le=20)
    sort: str = Field(default="MOST_RECENT")
    target_reviews_count: int | None = Field(default=None, ge=1, le=10000)
    max_run_cycles: int = Field(default=20, ge=1, le=500)
    discovery_terms: list[str] | None = None
    exclude_app_ids: list[str] = Field(default_factory=list)
    exclude_app_name_keywords: list[str] = Field(default_factory=list)
