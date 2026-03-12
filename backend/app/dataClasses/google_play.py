"""Dataclasses used by Google Play scraper services."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from google_play_scraper.features.reviews import _ContinuationToken
from app.pydanticSchemas.google_play.response import ScrapeGoogleAppStoreReviewResponse


@dataclass(frozen=True)
class AppFetchTask:
    """Represents one queued app review-fetch task for bounded-concurrency workers.

    Attributes:
        app_id: Google Play package identifier (for example `com.whatsapp`).
        app_name: Human-readable app name from discovery results.
        scan_term: Internal scan term that discovered this app in the current run.
        cursor: Saved continuation token to resume review pagination.
    """

    app_id: str
    app_name: str
    scan_term: str
    cursor: _ContinuationToken | None


@dataclass(frozen=True)
class DiscoverAppsResult:
    """Structured output from app discovery stage.

    Attributes:
        apps_to_fetch: Queue of app fetch tasks to process in this run.
        touched_scan_terms: List of scan terms that were processed.
        new_apps: Count of apps discovered for the first time.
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
        processed_apps: Number of apps whose reviews were processed.
        new_reviews: Number of quality-passed reviews collected in this run.
        output_lines: JSONL-formatted review lines for file storage.
        raw_records: Normalized records for database persistence.
        response_reviews: Reviews to return in the API response.
        errors: Non-fatal errors encountered during result application.
    """

    processed_apps: int
    new_reviews: int
    output_lines: list[str]
    raw_records: list[dict[str, Any]]
    response_reviews: list[ScrapeGoogleAppStoreReviewResponse]
    errors: list[dict[str, str]]


@dataclass(frozen=True)
class ExclusionFilters:
    """Normalized app exclusion filters used during discovery.

    Attributes:
        excluded_app_ids: Set of app IDs to skip during discovery.
        excluded_app_name_keywords: Lowercase keyword list to filter apps by name.
    """

    excluded_app_ids: set[str]
    excluded_app_name_keywords: list[str]


@dataclass
class AppReviewFetchResult:
    """Container for one app review pagination task result.

    Attributes:
        app_id: Google Play package identifier that was scraped.
        app_name: Human-readable app name discovered from search results.
        query: Discovery query term that produced the app in the current run.
        pages_done: Number of review pages fetched for this app in this run.
        rows: Raw review dictionaries returned by the scraper.
        next_cursor: Continuation token to resume pagination in future runs.
        completed: Whether pagination reached the end (no next cursor).
        errors: Non-fatal errors captured during this app fetch operation.
    """

    app_id: str
    app_name: str
    query: str
    pages_done: int
    rows: list[dict[str, Any]]
    next_cursor: _ContinuationToken | None
    completed: bool
    errors: list[dict[str, str]]