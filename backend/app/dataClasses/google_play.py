"""Dataclasses used by Google Play scraper services."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from google_play_scraper.features.reviews import _ContinuationToken
from app.schemas.google_play.response import ScrapeGoogleAppStoreReviewResponse


@dataclass(frozen=True)
class AppFetchTask:
    """Represents one queued app review-fetch task for bounded-concurrency workers."""

    app_id: str
    app_name: str
    scan_term: str
    cursor: _ContinuationToken | None


@dataclass(frozen=True)
class DiscoverAppsResult:
    """Structured output from app discovery stage."""

    apps_to_fetch: list[AppFetchTask]
    touched_scan_terms: list[str]
    new_apps: int
    errors: list[dict[str, str]]


@dataclass(frozen=True)
class ApplyFetchResults:
    """Structured output from fetch-result application stage."""

    processed_apps: int
    new_reviews: int
    output_lines: list[str]
    raw_records: list[dict[str, Any]]
    response_reviews: list[ScrapeGoogleAppStoreReviewResponse]
    errors: list[dict[str, str]]


@dataclass(frozen=True)
class ExclusionFilters:
    """Normalized app exclusion filters used during discovery."""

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


@dataclass(frozen=True)
class QualityDecision:
    """Quality score output consumed by raw review persistence."""

    score: int
    passed: bool
    reasons: list[str]
    version: str = "v1"
