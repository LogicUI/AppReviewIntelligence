"""Core business logic for Google Play scraping and checkpoint updates."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import HTTPException
from google_play_scraper import Sort, reviews, search
from google_play_scraper.features.reviews import _ContinuationToken

from app.config import DEFAULT_SCAN_TERMS
from app.dataClasses.google_play import AppReviewFetchResult
from app.schemas.google_play.exception import ScrapeGoogleAppStoreException
from app.schemas.google_play.request import ScrapeGoogleAppStoreRequest
from app.schemas.google_play.response import (
    ScrapeGoogleAppStoreCheckpointResponse,
    ScrapeGoogleAppStoreReviewResponse,
    ScrapeGoogleAppStoreResponse,
)
from app.services.state_store import append_reviews, build_checkpoint_summary, load_state, save_state, utc_now_iso


def token_to_json(token: _ContinuationToken | None) -> dict[str, Any] | None:
    """Serialize a Google Play continuation token for checkpoint storage.

    Args:
        token: Runtime continuation token returned by `google_play_scraper.reviews`.

    Returns:
        dict[str, Any] | None: JSON-safe token payload when token exists,
        otherwise `None`.
    """

    if token is None:
        return None
    return {
        "token": token.token,
        "lang": token.lang,
        "country": token.country,
        "sort": int(token.sort),
        "count": token.count,
        "filter_score_with": token.filter_score_with,
        "filter_device_with": token.filter_device_with,
    }


def token_from_json(raw: dict[str, Any] | None) -> _ContinuationToken | None:
    """Restore continuation token object from checkpoint JSON payload.

    Args:
        raw: Serialized token data read from checkpoint storage.

    Returns:
        _ContinuationToken | None: Token usable by `reviews(...)`, or `None`
        when no token was previously stored.
    """

    if not raw:
        return None
    return _ContinuationToken(
        token=raw["token"],
        lang=raw["lang"],
        country=raw["country"],
        sort=Sort(raw["sort"]),
        count=raw["count"],
        filter_score_with=raw["filter_score_with"],
        filter_device_with=raw["filter_device_with"],
    )


def _get_scan_terms(state: dict[str, Any]) -> list[str]:
    """Return active internal scan terms used for app discovery.

    Args:
        state: Mutable checkpoint dictionary loaded from storage.

    Returns:
        list[str]: Internal scan terms list used for deterministic progression.
    """

    terms = state.get("scan_terms") or DEFAULT_SCAN_TERMS
    state["scan_terms"] = terms
    return terms


def _parse_sort_or_400(sort_name: str) -> Sort:
    """Parse review sort mode or raise an API validation error.

    Args:
        sort_name: User-provided sort value.

    Returns:
        Sort: Enum value expected by google-play-scraper.

    Raises:
        HTTPException: If `sort_name` is not a valid sort enum member.
    """

    try:
        return Sort[sort_name.upper()]
    except KeyError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid sort '{sort_name}'. Use one of: {', '.join(s.name for s in Sort)}",
        ) from exc


async def _discover_apps(
    req: ScrapeGoogleAppStoreRequest,
    state: dict[str, Any],
    scan_terms: list[str],
    seen_app_ids: set[str],
    completed_apps: set[str],
) -> tuple[list[tuple[str, str, str, _ContinuationToken | None]], list[str], int, list[dict[str, str]]]:
    """Discover apps from query seeds and prepare app fetch tasks.

    Args:
        req: Scrape runtime options.
        state: Mutable checkpoint state used for query cursor progression.
        scan_terms: Active internal scan term list.
        seen_app_ids: Mutable dedupe set of already discovered app IDs.
        completed_apps: Set of apps whose review pagination is exhausted.

    Returns:
        tuple[list[tuple[str, str, str, _ContinuationToken | None]], list[str], int, list[dict[str, str]]]:
        - queued app fetch tuples (`app_id`, `app_name`, `scan_term`, `cursor`)
        - queries touched in this run
        - newly discovered app count
        - non-fatal discovery errors
    """

    apps_to_fetch: list[tuple[str, str, str, _ContinuationToken | None]] = []
    touched_scan_terms: list[str] = []
    errors: list[dict[str, str]] = []
    new_apps = 0

    for _ in range(req.scan_terms_per_run):
        if not scan_terms:
            break

        scan_index = state["scan_index"] % len(scan_terms)
        scan_term = scan_terms[scan_index]
        touched_scan_terms.append(scan_term)
        state["scan_index"] = (scan_index + 1) % len(scan_terms)

        try:
            app_rows = await asyncio.to_thread(
                search,
                query=scan_term,
                n_hits=req.apps_per_term,
                lang=req.lang,
                country=req.country,
            )
        except Exception as exc:  # noqa: BLE001
            errors.append({"stage": "search", "query": scan_term, "error": str(exc)})
            continue

        for app_row in app_rows:
            app_id = app_row.get("appId")
            if not app_id:
                continue
            if app_id not in seen_app_ids:
                seen_app_ids.add(app_id)
                new_apps += 1
            if app_id in completed_apps:
                continue
            app_name = str(app_row.get("title") or app_id)
            cursor = token_from_json(state["app_review_tokens"].get(app_id))
            apps_to_fetch.append((app_id, app_name, scan_term, cursor))

    return apps_to_fetch, touched_scan_terms, new_apps, errors


async def fetch_reviews_for_app(
    app_id: str,
    app_name: str,
    scan_term: str,
    req: ScrapeGoogleAppStoreRequest,
    selected_sort: Sort,
    start_cursor: _ContinuationToken | None,
) -> AppReviewFetchResult:
    """Fetch review pages for one app, starting from a saved cursor.

    The underlying scraper is sync, so each page call is delegated via `asyncio.to_thread`.

    Args:
        app_id: Google Play package id (for example `com.whatsapp`).
        app_name: Human-readable app name from discovery results.
        scan_term: Internal scan term that discovered this app in the current run.
        req: Scrape request settings including locale and pagination limits.
        selected_sort: Parsed review sort mode (`Sort.NEWEST`, etc.).
        start_cursor: Saved continuation token to resume review pagination.

    Returns:
        AppReviewFetchResult: Aggregated review rows, cursor progression,
        page count, and non-fatal fetch errors for this app.
    """

    rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    cursor = start_cursor
    pages_done = 0

    for _ in range(req.review_pages_per_app):
        try:
            batch_rows, next_cursor = await asyncio.to_thread(
                reviews,
                app_id,
                lang=req.lang,
                country=req.country,
                sort=selected_sort,
                count=req.review_batch_size,
                continuation_token=cursor,
            )
        except Exception as exc:  # noqa: BLE001
            errors.append({"stage": "reviews", "appId": app_id, "error": str(exc)})
            break

        rows.extend(batch_rows)
        pages_done += 1
        cursor = next_cursor
        if cursor is None:
            break

    return AppReviewFetchResult(
        app_id=app_id,
        app_name=app_name,
        query=scan_term,
        pages_done=pages_done,
        rows=rows,
        next_cursor=cursor,
        completed=cursor is None,
        errors=errors,
    )


async def _fetch_all_reviews(
    req: ScrapeGoogleAppStoreRequest,
    selected_sort: Sort,
    apps_to_fetch: list[tuple[str, str, str, _ContinuationToken | None]],
) -> list[AppReviewFetchResult]:
    """Fetch reviews for all queued apps with bounded concurrency.

    Args:
        req: Scrape request containing `max_concurrency` and page limits.
        selected_sort: Parsed review sort mode.
        apps_to_fetch: Queue of app id, app name, source term, and cursor tuples.

    Returns:
        list[AppReviewFetchResult]: Fetch result for each queued app.

    Raises:
        HTTPException: If `max_concurrency` is less than 1.
    """

    if req.max_concurrency < 1:
        raise HTTPException(status_code=400, detail="max_concurrency must be >= 1")

    sem = asyncio.Semaphore(req.max_concurrency)

    async def _run_with_limit(item: tuple[str, str, str, _ContinuationToken | None]) -> AppReviewFetchResult:
        app_id, app_name, scan_term, cursor = item
        async with sem:
            return await fetch_reviews_for_app(app_id, app_name, scan_term, req, selected_sort, cursor)

    return await asyncio.gather(*(_run_with_limit(item) for item in apps_to_fetch))


def _apply_fetch_results(
    state: dict[str, Any],
    results: list[AppReviewFetchResult],
    seen_review_ids: set[str],
    completed_apps: set[str],
) -> tuple[int, int, list[str], list[ScrapeGoogleAppStoreReviewResponse], list[dict[str, str]]]:
    """Apply fetch results to checkpoint state and produce output lines.

    Args:
        state: Mutable checkpoint state being updated in-memory.
        results: Review fetch outcomes for all queued apps.
        seen_review_ids: Mutable set used for review-level deduplication.
        completed_apps: Mutable set tracking apps with exhausted pagination.

    Returns:
        tuple[int, int, list[str], list[ScrapeGoogleAppStoreReviewResponse], list[dict[str, str]]]:
        - processed app count
        - new unique review count
        - encoded JSONL lines for output appending
        - end-user review objects for API response
        - non-fatal errors collected from app fetch tasks
    """

    processed_apps = 0
    new_reviews = 0
    output_lines: list[str] = []
    response_reviews: list[ScrapeGoogleAppStoreReviewResponse] = []
    errors: list[dict[str, str]] = []

    for result in results:
        processed_apps += 1
        errors.extend(result.errors)

        start_page = int(state["app_review_pages"].get(result.app_id, 0))
        state["app_review_pages"][result.app_id] = start_page + result.pages_done

        if result.completed:
            state["app_review_tokens"].pop(result.app_id, None)
            completed_apps.add(result.app_id)
        else:
            state["app_review_tokens"][result.app_id] = token_to_json(result.next_cursor)

        for item in result.rows:
            review_id = item.get("reviewId")
            if not review_id or review_id in seen_review_ids:
                continue
            seen_review_ids.add(review_id)
            new_reviews += 1
            output_lines.append(
                json.dumps(
                    {
                        "scraped_at": utc_now_iso(),
                        "appId": result.app_id,
                        "query": result.query,
                        "review": item,
                    },
                    ensure_ascii=True,
                    default=str,
                )
                + "\n"
            )
            response_reviews.append(
                ScrapeGoogleAppStoreReviewResponse(
                    appId=result.app_id,
                    appName=result.app_name,
                    review=item,
                )
            )

    return processed_apps, new_reviews, output_lines, response_reviews, errors


def _finalize_state(
    state: dict[str, Any],
    seen_app_ids: set[str],
    seen_review_ids: set[str],
    completed_apps: set[str],
) -> None:
    """Write final dedupe sets and metadata back into checkpoint state.

    Args:
        state: Mutable checkpoint dictionary to be persisted.
        seen_app_ids: Final dedupe set of discovered app IDs.
        seen_review_ids: Final dedupe set of stored review IDs.
        completed_apps: Final set of apps with fully consumed review pages.
    """

    state["seen_app_ids"] = sorted(seen_app_ids)
    state["seen_review_ids"] = sorted(seen_review_ids)
    state["completed_apps"] = sorted(completed_apps)
    state["last_run_at"] = utc_now_iso()


async def run_scrape(req: ScrapeGoogleAppStoreRequest) -> ScrapeGoogleAppStoreResponse:
    """Execute one resumable scrape cycle and persist checkpoint/output updates.

    Workflow:
        1. Load checkpoint state.
        2. Discover apps from internal scan terms via Google Play search.
        3. Fetch reviews concurrently per app with bounded concurrency.
        4. Deduplicate by `appId` and `reviewId`.
        5. Persist appended reviews and updated checkpoint state.

    Args:
        req: Scrape execution parameters from the API request.

    Returns:
        ScrapeGoogleAppStoreResponse: End-user payload containing unique reviews
        collected in this run and non-fatal scrape errors.

    Raises:
        HTTPException: If request parameters are invalid (for example unknown
        sort value or invalid concurrency).
    """

    state = load_state()
    scan_terms = _get_scan_terms(state)
    selected_sort = _parse_sort_or_400(req.sort)

    seen_app_ids = set(state["seen_app_ids"])
    seen_review_ids = set(state["seen_review_ids"])
    completed_apps = set(state["completed_apps"])

    apps_to_fetch, _touched_scan_terms, _new_apps, discover_errors = await _discover_apps(
        req=req,
        state=state,
        scan_terms=scan_terms,
        seen_app_ids=seen_app_ids,
        completed_apps=completed_apps,
    )

    fetch_results = await _fetch_all_reviews(req, selected_sort, apps_to_fetch)
    _processed_apps, _new_reviews, output_lines, response_reviews, fetch_errors = _apply_fetch_results(
        state=state,
        results=fetch_results,
        seen_review_ids=seen_review_ids,
        completed_apps=completed_apps,
    )

    append_reviews(output_lines)
    _finalize_state(state, seen_app_ids, seen_review_ids, completed_apps)
    save_state(state)

    all_errors = (discover_errors + fetch_errors)[:50]

    return ScrapeGoogleAppStoreResponse(
        status="ok",
        reviews=response_reviews,
        reviews_count=len(response_reviews),
        errors=[ScrapeGoogleAppStoreException(**err) for err in all_errors],
    )


def get_checkpoint() -> ScrapeGoogleAppStoreCheckpointResponse:
    """Read the current checkpoint summary from persisted state.

    Returns:
        dict[str, Any]: Current cursor position and dedupe/pagination counters.
    """

    return ScrapeGoogleAppStoreCheckpointResponse(**build_checkpoint_summary(load_state()))
