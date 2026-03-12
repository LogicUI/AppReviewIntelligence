"""Response payload models for Reddit scraping endpoints."""

from typing import Any

from pydantic import BaseModel

from app.pydanticSchemas.reddit.exception import ScrapeRedditException


class ScrapeRedditCheckpointResponse(BaseModel):
    """Reduced checkpoint state exposed by status and scrape responses.

    Attributes:
        scan_index: Current index in internal scan term list.
        scan_terms_count: Total number of scan terms configured.
        seen_app_count: Total unique subreddits already discovered.
        seen_review_count: Total unique post IDs already stored.
        apps_with_review_cursor: Subreddits still holding pagination cursors.
        completed_app_count: Subreddits with fully exhausted post pagination.
        last_run_at: UTC timestamp of latest completed scrape cycle.
    """

    scan_index: int
    scan_terms_count: int
    seen_app_count: int
    seen_review_count: int
    apps_with_review_cursor: int
    completed_app_count: int
    last_run_at: str | None


class ScrapeRedditReviewResponse(BaseModel):
    """One unique post returned to end users from the scrape run.

    Attributes:
        appId: Subreddit name where the post was collected.
        appName: Subreddit display title.
        review: Raw post payload from Reddit scraper.
    """

    appId: str
    appName: str
    review: dict[str, Any]


class ScrapeRedditResponse(BaseModel):
    """Output contract returned by `POST /v1/scrape-reddit`.

    Attributes:
        status: High-level execution status string.
        reviews: Unique posts collected during this run.
        reviews_count: Total number of items in `reviews`.
        errors: Non-fatal errors captured during search/post steps.
    """

    status: str
    reviews: list[ScrapeRedditReviewResponse]
    reviews_count: int
    errors: list[ScrapeRedditException]
