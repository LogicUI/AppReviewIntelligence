"""Dataclasses used by Google Play scraper services."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from google_play_scraper.features.reviews import _ContinuationToken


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
