"""Core business logic for Apple App Store scraping and checkpoint updates."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

from fastapi import HTTPException

from app.config import DEFAULT_EXCLUDED_APP_IDS, DEFAULT_SCAN_TERMS
from app.dataClasses.apple_app_store import (
    AppFetchTask,
    ApplyFetchResults,
    AppReviewFetchResult,
    DiscoverAppsResult,
    ExclusionFilters,
)
from app.pydanticSchemas.apple_app_store.exception import ScrapeAppleAppStoreException
from app.pydanticSchemas.apple_app_store.request import ScrapeAppleAppStoreRequest
from app.pydanticSchemas.apple_app_store.response import (
    ScrapeAppleAppStoreResponse,
    ScrapeAppleAppStoreReviewResponse,
)
from app.services.apple_app_store_service.checkpoint_service import (
    append_raw_records,
    append_reviews,
    load_state,
    save_state,
)
from app.services.shared.quality_filter_service import evaluate_review_quality
from app.services.shared.time_utils import utc_now_iso


def _load_json(url: str) -> dict[str, Any]:
    """Fetch and parse JSON response from Apple App Store API endpoint.

    Args:
        url: Full Apple iTunes RSS API URL to fetch.

    Returns:
        dict[str, Any]: Parsed JSON response payload.

    Raises:
        HTTPException: If request fails or returns non-JSON response.
    """
    req = Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; app-intelligence/1.0)"})
    with urlopen(req, timeout=20) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


def _get_scan_terms(state: dict[str, Any]) -> list[str]:
    """Extract scan terms from state or use defaults.

    Args:
        state: Checkpoint state dict that may contain scan_terms.

    Returns:
        list[str]: List of search terms for app discovery.
    """
    terms = state.get("scan_terms") or DEFAULT_SCAN_TERMS
    state["scan_terms"] = terms
    return terms


def _effective_scan_terms(
    req: ScrapeAppleAppStoreRequest,
    state: dict[str, Any],
) -> list[str]:
    """Determine effective scan terms from request or checkpoint state.

    Args:
        req: Scrape request that may override discovery terms.
        state: Checkpoint state dict with default scan terms.

    Returns:
        list[str]: Cleaned, non-empty list of search terms.
    """


def _effective_scan_terms(
    req: ScrapeAppleAppStoreRequest,
    state: dict[str, Any],
) -> list[str]:
    """Determine effective scan terms from request or checkpoint state.

    Args:
        req: Scrape request that may override discovery terms.
        state: Checkpoint state dict with default scan terms.

    Returns:
        list[str]: Cleaned, non-empty list of search terms.
    """
    if req.discovery_terms:
        cleaned = [term.strip() for term in req.discovery_terms if term.strip()]
        return cleaned or _get_scan_terms(state)
    return _get_scan_terms(state)


def _build_exclusions(req: ScrapeAppleAppStoreRequest) -> ExclusionFilters:
    """Build exclusion filters from defaults and request parameters.

    Args:
        req: Scrape request with exclusion criteria.

    Returns:
        ExclusionFilters: Dataclass with excluded app IDs and name keywords.
    """


def _build_exclusions(req: ScrapeAppleAppStoreRequest) -> ExclusionFilters:
    """Build exclusion filters from defaults and request parameters.

    Args:
        req: Scrape request with exclusion criteria.

    Returns:
        ExclusionFilters: Dataclass with excluded app IDs and name keywords.
    """
    excluded_ids = set(DEFAULT_EXCLUDED_APP_IDS)
    excluded_ids.update(app_id.strip() for app_id in req.exclude_app_ids if app_id.strip())
    excluded_keywords = [kw.strip().lower() for kw in req.exclude_app_name_keywords if kw.strip()]
    return ExclusionFilters(
        excluded_app_ids=excluded_ids,
        excluded_app_name_keywords=excluded_keywords,
    )


def _parse_sort_or_400(sort_name: str) -> str:
    """Validate and normalize sort option for Apple App Store reviews.

    Args:
        sort_name: Raw sort string from request.

    Returns:
        str: Normalized sort option (currently only "MOST_RECENT" supported).

    Raises:
        HTTPException: If sort option is not supported.
    """
    normalized = sort_name.strip().upper()
    if normalized in {"MOST_RECENT", "NEWEST"}:
        return "MOST_RECENT"
    raise HTTPException(
        status_code=400,
        detail="Invalid sort for Apple App Store. Use MOST_RECENT.",
    )


def _search_apps(
    *,
    scan_term: str,
    limit: int,
    country: str,
    lang: str,
) -> list[dict[str, Any]]:
    """Search Apple App Store for apps matching a scan term.

    Args:
        scan_term: Search query for app discovery.
        limit: Maximum number of results to return.
        country: App Store country code (e.g., 'us', 'gb').
        lang: Language code for results (e.g., 'en_us').

    Returns:
        list[dict[str, Any]]: List of app metadata dicts from search results.
    """
    encoded_term = quote_plus(scan_term)
    url = (
        "https://itunes.apple.com/search"
        f"?term={encoded_term}&country={country}&entity=software&limit={limit}&lang={lang}"
    )
    payload = _load_json(url)
    rows = payload.get("results")
    return rows if isinstance(rows, list) else []


async def _discover_apps(
    req: ScrapeAppleAppStoreRequest,
    state: dict[str, Any],
    scan_terms: list[str],
    seen_app_ids: set[str],
    completed_apps: set[str],
    excluded_app_ids: set[str],
    excluded_app_name_keywords: list[str],
) -> DiscoverAppsResult:
    """Discover apps to fetch by iterating through scan terms with pagination.

    Args:
        req: Scrape request controlling discovery parameters.
        state: Checkpoint state dict with scan_index.
        scan_terms: List of search terms for app discovery.
        seen_app_ids: Set of app IDs already encountered.
        completed_apps: Set of apps with fully fetched reviews.
        excluded_app_ids: Set of app IDs to skip.
        excluded_app_name_keywords: List of keyword strings to filter out.

    Returns:
        DiscoverAppsResult: Dataclass with apps_to_fetch list, touched_scan_terms,
        new_apps count, and any errors encountered.
    """
    apps_to_fetch: list[AppFetchTask] = []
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
                _search_apps,
                scan_term=scan_term,
                limit=req.apps_per_term,
                country=req.country,
                lang=req.lang,
            )
        except Exception as exc:  # noqa: BLE001
            errors.append({"stage": "search", "query": scan_term, "error": str(exc)})
            continue

        for app_row in app_rows:
            raw_app_id = app_row.get("trackId") or app_row.get("bundleId")
            if raw_app_id is None:
                continue
            app_id = str(raw_app_id)
            app_name = str(
                app_row.get("trackName")
                or app_row.get("trackCensoredName")
                or app_row.get("bundleId")
                or app_id
            )
            app_name_lc = app_name.lower()
            if app_id in excluded_app_ids:
                continue
            if any(keyword in app_name_lc for keyword in excluded_app_name_keywords):
                continue
            if app_id not in seen_app_ids:
                seen_app_ids.add(app_id)
                new_apps += 1
            if app_id in completed_apps:
                continue

            start_page = int(state["app_review_pages"].get(app_id, 0)) + 1
            apps_to_fetch.append(
                AppFetchTask(
                    app_id=app_id,
                    app_name=app_name,
                    scan_term=scan_term,
                    start_page=start_page,
                )
            )

    return DiscoverAppsResult(
        apps_to_fetch=apps_to_fetch,
        touched_scan_terms=touched_scan_terms,
        new_apps=new_apps,
        errors=errors,
    )


def _extract_feed_entries(feed_payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract review entries from Apple RSS feed response.

    Args:
        feed_payload: Full JSON response from Apple RSS reviews endpoint.

    Returns:
        list[dict[str, Any]]: List of review entry dicts, empty if feed structure invalid.
    """


def _extract_feed_entries(feed_payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract review entries from Apple RSS feed response.

    Args:
        feed_payload: Full JSON response from Apple RSS reviews endpoint.

    Returns:
        list[dict[str, Any]]: List of review entry dicts, empty if feed structure invalid.
    """
    feed = feed_payload.get("feed")
    if not isinstance(feed, dict):
        return []
    entries = feed.get("entry")
    if not isinstance(entries, list):
        return []
    return entries


def _normalize_review_rows(entries: list[dict[str, Any]], batch_size: int) -> list[dict[str, Any]]:
    """Normalize Apple RSS feed entries to standard review row format.

    Args:
        entries: Raw review entry dicts from RSS feed.
        batch_size: Maximum number of rows to return.

    Returns:
        list[dict[str, Any]]: Normalized review rows with reviewId, content, score,
        at, title, userName, and voteCount fields.
    """

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        review_id = str(entry.get("id", {}).get("label") or "")
        content = str(entry.get("content", {}).get("label") or "")
        if not review_id or not content:
            continue

        rating_raw = entry.get("im:rating", {}).get("label")
        try:
            rating = int(rating_raw) if rating_raw is not None else None
        except (TypeError, ValueError):
            rating = None

        rows.append(
            {
                "reviewId": review_id,
                "content": content,
                "score": rating,
                "at": entry.get("updated", {}).get("label"),
                "title": entry.get("title", {}).get("label"),
                "userName": entry.get("author", {}).get("name", {}).get("label"),
                "voteCount": None,
            }
        )

    return rows[:batch_size]


def _fetch_reviews_page(
    *,
    app_id: str,
    country: str,
    page: int,
) -> list[dict[str, Any]]:
    """Fetch one page of reviews from Apple RSS feed endpoint.

    Args:
        app_id: Apple app ID (numeric string).
        country: App Store country code.
        page: Page number to fetch (1-indexed).

    Returns:
        list[dict[str, Any]]: Raw review entry dicts from RSS feed, skipping
        first entry which is typically metadata.
    """


def _fetch_reviews_page(
    *,
    app_id: str,
    country: str,
    page: int,
) -> list[dict[str, Any]]:
    """Fetch one page of reviews from Apple RSS feed endpoint.

    Args:
        app_id: Apple app ID (numeric string).
        country: App Store country code.
        page: Page number to fetch (1-indexed).

    Returns:
        list[dict[str, Any]]: Raw review entry dicts from RSS feed, skipping
        first entry which is typically metadata.
    """
    url = (
        f"https://itunes.apple.com/{country}/rss/customerreviews/"
        f"page={page}/id={app_id}/sortby=mostrecent/json"
    )
    payload = _load_json(url)
    entries = _extract_feed_entries(payload)
    if len(entries) <= 1:
        return []
    return entries[1:]


async def fetch_reviews_for_app(
    app_id: str,
    app_name: str,
    scan_term: str,
    req: ScrapeAppleAppStoreRequest,
    selected_sort: str,
    start_page: int,
) -> AppReviewFetchResult:
    """Fetch multiple pages of reviews for a single app with pagination.

    Args:
        app_id: Apple app ID to fetch reviews for.
        app_name: Human-readable app name for context.
        scan_term: Search term that discovered this app.
        req: Scrape request controlling page depth and batch size.
        selected_sort: Sort order (currently must be "MOST_RECENT").
        start_page: Starting page number for pagination.

    Returns:
        AppReviewFetchResult: Dataclass with app_id, app_name, query, pages_done,
        rows list, next_page number, completed flag, and any errors.
    """
    del selected_sort  # currently only MOST_RECENT is supported by Apple feed endpoint

    rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    page = start_page
    pages_done = 0
    completed = False

    for _ in range(req.review_pages_per_app):
        try:
            page_entries = await asyncio.to_thread(
                _fetch_reviews_page,
                app_id=app_id,
                country=req.country,
                page=page,
            )
        except Exception as exc:  # noqa: BLE001
            errors.append({"stage": "reviews", "appId": app_id, "error": str(exc)})
            break

        page_rows = _normalize_review_rows(page_entries, req.review_batch_size)
        if not page_rows:
            completed = True
            break

        rows.extend(page_rows)
        pages_done += 1
        page += 1

        if len(page_rows) < req.review_batch_size:
            completed = True
            break

    return AppReviewFetchResult(
        app_id=app_id,
        app_name=app_name,
        query=scan_term,
        pages_done=pages_done,
        rows=rows,
        next_page=page,
        completed=completed,
        errors=errors,
    )


async def _fetch_all_reviews(
    req: ScrapeAppleAppStoreRequest,
    selected_sort: str,
    apps_to_fetch: list[AppFetchTask],
) -> list[AppReviewFetchResult]:
    """Fetch reviews for multiple apps concurrently with bounded concurrency.

    Args:
        req: Scrape request with max_concurrency limit.
        selected_sort: Sort order for all fetches.
        apps_to_fetch: List of app fetch tasks with metadata.

    Returns:
        list[AppReviewFetchResult]: Fetch results for each app, same order as input.

    Raises:
        HTTPException: If max_concurrency is less than 1.
    """
    if req.max_concurrency < 1:
        raise HTTPException(status_code=400, detail="max_concurrency must be >= 1")

    sem = asyncio.Semaphore(req.max_concurrency)

    async def _run_with_limit(item: AppFetchTask) -> AppReviewFetchResult:
        async with sem:
            return await fetch_reviews_for_app(
                item.app_id,
                item.app_name,
                item.scan_term,
                req,
                selected_sort,
                item.start_page,
            )

    return await asyncio.gather(*(_run_with_limit(item) for item in apps_to_fetch))


def _apply_fetch_results(
    state: dict[str, Any],
    results: list[AppReviewFetchResult],
    seen_review_ids: set[str],
    completed_apps: set[str],
) -> ApplyFetchResults:
    """Process fetch results, update checkpoint, and build output records.

    Args:
        state: Checkpoint state dict to update with progress.
        results: Fetch results from one or more apps.
        seen_review_ids: Set to dedupe reviews across fetches.
        completed_apps: Set to track apps fully scraped.

    Returns:
        ApplyFetchResults: Dataclass with processed_apps count, new_reviews count,
        output_lines for file, raw_records for database, response_reviews for API,
        and any errors.
    """
    processed_apps = 0
    new_reviews = 0
    output_lines: list[str] = []
    response_reviews: list[ScrapeAppleAppStoreReviewResponse] = []
    raw_records: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for result in results:
        processed_apps += 1
        errors.extend(result.errors)

        start_page = int(state["app_review_pages"].get(result.app_id, 0))
        state["app_review_pages"][result.app_id] = start_page + result.pages_done

        if result.completed:
            completed_apps.add(result.app_id)

        for item in result.rows:
            review_id = item.get("reviewId")
            if not review_id or review_id in seen_review_ids:
                continue
            seen_review_ids.add(review_id)
            quality = evaluate_review_quality(
                str(item.get("content") or ""), item.get("voteCount")
            )
            if quality.passed:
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
                    ScrapeAppleAppStoreReviewResponse(
                        appId=result.app_id,
                        appName=result.app_name,
                        review=item,
                    )
                )

            raw_records.append(
                {
                    "review_id": review_id,
                    "app_id": result.app_id,
                    "app_name": result.app_name,
                    "scan_term": result.query,
                    "source_type": "apple_app_store",
                    "source_name": result.app_name,
                    "url": f"https://apps.apple.com/{state.get('country', 'us')}/app/id{result.app_id}",
                    "title": item.get("title"),
                    "raw_text": str(item.get("content") or ""),
                    "rating": item.get("score"),
                    "reviewed_at": item.get("at"),
                    "review_payload": item,
                    "quality_score": quality.score,
                    "quality_pass": quality.passed,
                    "quality_reasons": quality.reasons,
                    "quality_version": quality.version,
                }
            )

    return ApplyFetchResults(
        processed_apps=processed_apps,
        new_reviews=new_reviews,
        output_lines=output_lines,
        raw_records=raw_records,
        response_reviews=response_reviews,
        errors=errors,
    )


def _finalize_state(
    state: dict[str, Any],
    seen_app_ids: set[str],
    seen_review_ids: set[str],
    completed_apps: set[str],
) -> None:
    """Update checkpoint state with sorted dedupe sets and timestamp.

    Args:
        state: Checkpoint state dict to update in-place.
        seen_app_ids: Set of all app IDs encountered.
        seen_review_ids: Set of all review IDs encountered.
        completed_apps: Set of apps with fully scraped reviews.
    """


def _finalize_state(
    state: dict[str, Any],
    seen_app_ids: set[str],
    seen_review_ids: set[str],
    completed_apps: set[str],
) -> None:
    """Update checkpoint state with sorted dedupe sets and timestamp.

    Args:
        state: Checkpoint state dict to update in-place.
        seen_app_ids: Set of all app IDs encountered.
        seen_review_ids: Set of all review IDs encountered.
        completed_apps: Set of apps with fully scraped reviews.
    """
    state["seen_app_ids"] = sorted(seen_app_ids)
    state["seen_review_ids"] = sorted(seen_review_ids)
    state["completed_apps"] = sorted(completed_apps)
    state["last_run_at"] = utc_now_iso()


async def run_scrape(req: ScrapeAppleAppStoreRequest) -> ScrapeAppleAppStoreResponse:
    """Run resumable Apple App Store scrape with checkpoint persistence.

    Orchestrates multi-cycle scraping that discovers apps, fetches reviews,
    applies quality filters, persists results, and updates checkpoint state.

    Args:
        req: Scrape request controlling all scrape parameters including locale,
            discovery breadth, pagination depth, concurrency limits, and optional
            target review count for early termination.

    Returns:
        ScrapeAppleAppStoreResponse: Scrape result with status, list of captured
        reviews (up to target_reviews_count if specified), total count, and
        non-fatal errors encountered during scraping.
    """
    state = load_state()
    state["country"] = req.country
    scan_terms = _effective_scan_terms(req, state)
    selected_sort = _parse_sort_or_400(req.sort)
    target_reviews = req.target_reviews_count
    cycle_limit = req.max_run_cycles if target_reviews else 1
    exclusions = _build_exclusions(req)

    seen_app_ids = set(state["seen_app_ids"])
    seen_review_ids = set(state["seen_review_ids"])
    completed_apps = set(state["completed_apps"])

    all_output_lines: list[str] = []
    all_raw_records: list[dict[str, Any]] = []
    all_response_reviews: list[ScrapeAppleAppStoreReviewResponse] = []
    all_errors: list[dict[str, str]] = []

    for _ in range(cycle_limit):
        discover_result = await _discover_apps(
            req=req,
            state=state,
            scan_terms=scan_terms,
            seen_app_ids=seen_app_ids,
            completed_apps=completed_apps,
            excluded_app_ids=exclusions.excluded_app_ids,
            excluded_app_name_keywords=exclusions.excluded_app_name_keywords,
        )
        all_errors.extend(discover_result.errors)

        if not discover_result.apps_to_fetch:
            if target_reviews and len(all_response_reviews) < target_reviews:
                continue
            break

        fetch_results = await _fetch_all_reviews(
            req,
            selected_sort,
            discover_result.apps_to_fetch,
        )
        apply_result = _apply_fetch_results(
            state=state,
            results=fetch_results,
            seen_review_ids=seen_review_ids,
            completed_apps=completed_apps,
        )

        all_errors.extend(apply_result.errors)
        all_output_lines.extend(apply_result.output_lines)
        all_raw_records.extend(apply_result.raw_records)
        all_response_reviews.extend(apply_result.response_reviews)

        if target_reviews and len(all_response_reviews) >= target_reviews:
            break

    if target_reviews:
        all_response_reviews = all_response_reviews[:target_reviews]

    append_raw_records(all_raw_records)
    append_reviews(all_output_lines)
    _finalize_state(state, seen_app_ids, seen_review_ids, completed_apps)
    save_state(state)

    return ScrapeAppleAppStoreResponse(
        status="ok",
        reviews=all_response_reviews,
        reviews_count=len(all_response_reviews),
        errors=[ScrapeAppleAppStoreException(**err) for err in all_errors[:50]],
    )
