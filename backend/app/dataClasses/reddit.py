"""Dataclasses used by Reddit scraper services."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.pydanticSchemas.reddit.response import ScrapeRedditReviewResponse


@dataclass(frozen=True)
class AppFetchTask:
    """Represents one queued subreddit fetch task for bounded-concurrency workers.

    Attributes:
        subreddit: Subreddit name to fetch posts from (for example 'productivity').
        subreddit_title: Human-readable subreddit display title.
        scan_term: Internal scan term that discovered this subreddit in the current run.
        after: Reddit pagination cursor for resuming from previous position.
    """

    subreddit: str
    subreddit_title: str
    scan_term: str
    after: str | None


@dataclass(frozen=True)
class DiscoverAppsResult:
    """Structured output from subreddit discovery stage.

    Attributes:
        apps_to_fetch: Queue of subreddit fetch tasks to process in this run.
        touched_scan_terms: List of scan terms that were processed.
        new_apps: Count of subreddits discovered for the first time.
        errors: Non-fatal errors encountered during discovery.
    """

    apps_to_fetch: list[AppFetchTask]
    touched_scan_terms: list[str]
    new_apps: int
    errors: list[dict[str, str]]


@dataclass(frozen=True)
class ApplyFetchResults:
    """Structured output from fetch-result application stage.

    Attributes:
        processed_apps: Number of subreddits whose posts were processed.
        new_reviews: Number of quality-passed posts collected in this run.
        output_lines: JSONL-formatted post lines for file storage.
        raw_records: Normalized records for database persistence.
        response_reviews: Posts to return in the API response.
        errors: Non-fatal errors encountered during result application.
    """

    processed_apps: int
    new_reviews: int
    output_lines: list[str]
    raw_records: list[dict[str, Any]]
    response_reviews: list[ScrapeRedditReviewResponse]
    errors: list[dict[str, str]]


@dataclass(frozen=True)
class ExclusionFilters:
    """Normalized exclusion filters used during subreddit discovery.

    Attributes:
        excluded_app_ids: Placeholder for compatibility (not used for Reddit).
        excluded_app_name_keywords: Subreddit keyword exclusions.
    """

    excluded_app_ids: set[str]
    excluded_app_name_keywords: list[str]


@dataclass
class AppReviewFetchResult:
    """Container for one subreddit pagination task result.

    Attributes:
        app_id: Subreddit name that was scraped.
        app_name: Subreddit display title.
        query: Discovery query term that produced the subreddit in the current run.
        pages_done: Number of post pages fetched for this subreddit in this run.
        rows: Raw post dictionaries returned by the scraper.
        next_cursor: Reddit 'after' cursor for resuming pagination.
        completed: Whether pagination reached the end (no more posts).
        errors: Non-fatal errors captured during this fetch operation.
    """

    app_id: str
    app_name: str
    query: str
    pages_done: int
    rows: list[dict[str, Any]]
    next_cursor: str | None
    completed: bool
    errors: list[dict[str, str]]
