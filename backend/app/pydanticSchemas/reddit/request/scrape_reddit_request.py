"""Request payload models for Reddit scraping endpoints."""

from pydantic import BaseModel, Field


class ScrapeRedditRequest(BaseModel):
    """Input contract for running one resumable Reddit scrape cycle.

    Attributes:
        country: Placeholder for compatibility (Reddit is not country-specific).
        lang: Placeholder for compatibility (Reddit is multi-language by default).
        scan_terms_per_run: Number of internal scan terms to process per call.
        apps_per_term: Maximum subreddits discovered from each scan term.
        review_batch_size: Number of posts requested per page call.
        review_pages_per_app: Number of pages to advance for each subreddit per run.
        max_concurrency: Max concurrent subreddit fetch tasks in async gather.
        sort: Post ordering strategy (`NEWEST`, `HOT`, `TOP`, etc.).
        target_reviews_count: Optional minimum number of unique posts to
            collect before ending this API run.
        max_run_cycles: Maximum internal scrape cycles executed in one API run.
            Used as a safety cap when `target_reviews_count` is set.
        discovery_terms: Optional custom discovery terms used instead of
            checkpoint scan terms for this API run.
        exclude_app_ids: Optional exact subreddits to exclude from discovery.
        exclude_app_name_keywords: Optional case-insensitive subreddit keywords
            used to exclude discovered subreddits.
    """

    country: str = "us"
    lang: str = "en"
    scan_terms_per_run: int = Field(default=3, ge=1, le=50)
    apps_per_term: int = Field(default=25, ge=1, le=250)
    review_batch_size: int = Field(default=50, ge=1, le=200)
    review_pages_per_app: int = Field(default=1, ge=1, le=20)
    max_concurrency: int = Field(default=5, ge=1, le=20)
    sort: str = Field(default="NEWEST")
    target_reviews_count: int | None = Field(default=None, ge=1, le=10000)
    max_run_cycles: int = Field(default=20, ge=1, le=500)
    discovery_terms: list[str] | None = None
    exclude_app_ids: list[str] = Field(default_factory=list)
    exclude_app_name_keywords: list[str] = Field(default_factory=list)
