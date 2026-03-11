"""Core business logic for Google Play scraping and checkpoint updates."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import HTTPException
from google_play_scraper import Sort, reviews, search
from google_play_scraper.features.reviews import _ContinuationToken

from app.config import DEFAULT_EXCLUDED_APP_IDS, DEFAULT_SCAN_TERMS
from app.dataClasses.google_play import (
    AppFetchTask,
    ApplyFetchResults,
    AppReviewFetchResult,
    DiscoverAppsResult,
    ExclusionFilters,
)
from app.schemas.google_play.exception import ScrapeGoogleAppStoreException
from app.schemas.google_play.request import ScrapeGoogleAppStoreRequest
from app.schemas.google_play.response import (
    ScrapeGoogleAppStoreReviewResponse,
    ScrapeGoogleAppStoreResponse,
)
from app.services.google_play_service.checkpoint_service import (
    append_raw_records,
    load_state,
    save_state,
)
from app.services.google_play_service.file_state_store import append_reviews
from app.services.google_play_service.quality_filter_service import (
    evaluate_review_quality,
)
from app.services.google_play_service.time_utils import utc_now_iso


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


def _effective_scan_terms(
    req: ScrapeGoogleAppStoreRequest, state: dict[str, Any]
) -> list[str]:
    """Resolve active scan terms for the current run.

    Args:
        req: Incoming scrape request that may provide custom discovery terms.
        state: Mutable checkpoint state used for default scan-term progression.

    Returns:
        list[str]: Custom terms when provided; otherwise checkpoint/default terms.
    """

    if req.discovery_terms:
        cleaned = [term.strip() for term in req.discovery_terms if term.strip()]
        return cleaned or _get_scan_terms(state)
    return _get_scan_terms(state)


def _build_exclusions(req: ScrapeGoogleAppStoreRequest) -> ExclusionFilters:
    """Build merged exclusion sets for app ID and app name keyword filters.

    Args:
        req: Incoming scrape request with optional exclusion overrides.

    Returns:
        ExclusionFilters: Normalized app IDs and lowercase keywords.
    """

    excluded_ids = set(DEFAULT_EXCLUDED_APP_IDS)
    excluded_ids.update(
        app_id.strip() for app_id in req.exclude_app_ids if app_id.strip()
    )
    excluded_keywords = [
        kw.strip().lower() for kw in req.exclude_app_name_keywords if kw.strip()
    ]
    return ExclusionFilters(
        excluded_app_ids=excluded_ids,
        excluded_app_name_keywords=excluded_keywords,
    )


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
    excluded_app_ids: set[str],
    excluded_app_name_keywords: list[str],
) -> DiscoverAppsResult:
    """Discover apps from query seeds and prepare app fetch tasks.

    Args:
        req: Scrape runtime options.
        state: Mutable checkpoint state used for query cursor progression.
        scan_terms: Active internal scan term list.
        seen_app_ids: Mutable dedupe set of already discovered app IDs.
        completed_apps: Set of apps whose review pagination is exhausted.
        excluded_app_ids: App IDs to exclude from discovery queue.
        excluded_app_name_keywords: Lowercase app-name keyword exclusions.

    Returns:
        DiscoverAppsResult: Structured discovery output containing queued app
        fetch tasks, touched terms, newly discovered app count, and non-fatal
        errors.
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
            app_name = str(app_row.get("title") or app_id)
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
            cursor = token_from_json(state["app_review_tokens"].get(app_id))
            apps_to_fetch.append(
                AppFetchTask(
                    app_id=app_id,
                    app_name=app_name,
                    scan_term=scan_term,
                    cursor=cursor,
                )
            )

    return DiscoverAppsResult(
        apps_to_fetch=apps_to_fetch,
        touched_scan_terms=touched_scan_terms,
        new_apps=new_apps,
        errors=errors,
    )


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
    apps_to_fetch: list[AppFetchTask],
) -> list[AppReviewFetchResult]:
    """Fetch reviews for all queued apps with bounded concurrency.

    Args:
        req: Scrape request containing `max_concurrency` and page limits.
        selected_sort: Parsed review sort mode.
        apps_to_fetch: Queue of structured app fetch tasks.

    Returns:
        list[AppReviewFetchResult]: Fetch result for each queued app.

    Raises:
        HTTPException: If `max_concurrency` is less than 1.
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
                item.cursor,
            )

    return await asyncio.gather(*(_run_with_limit(item) for item in apps_to_fetch))


def _apply_fetch_results(
    state: dict[str, Any],
    results: list[AppReviewFetchResult],
    seen_review_ids: set[str],
    completed_apps: set[str],
) -> ApplyFetchResults:
    """Apply fetch results to checkpoint state and produce output lines.

    Args:
        state: Mutable checkpoint state being updated in-memory.
        results: Review fetch outcomes for all queued apps.
        seen_review_ids: Mutable set used for review-level deduplication.
        completed_apps: Mutable set tracking apps with exhausted pagination.

    Returns:
        ApplyFetchResults: Structured values produced while applying
        fetched review pages into checkpoint/output state.
    """

    processed_apps = 0
    new_reviews = 0
    output_lines: list[str] = []
    response_reviews: list[ScrapeGoogleAppStoreReviewResponse] = []
    raw_records: list[dict[str, Any]] = []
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
            state["app_review_tokens"][result.app_id] = token_to_json(
                result.next_cursor
            )

        for item in result.rows:
            review_id = item.get("reviewId")
            if not review_id or review_id in seen_review_ids:
                continue
            seen_review_ids.add(review_id)
            quality = evaluate_review_quality(
                str(item.get("content") or ""), item.get("thumbsUpCount")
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
                    ScrapeGoogleAppStoreReviewResponse(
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
                    "source_type": "playstore",
                    "source_name": result.app_name,
                    "url": f"https://play.google.com/store/apps/details?id={result.app_id}",
                    "title": None,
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
    """Execute one or more resumable scrape cycles and persist updates.

    Workflow:
        1. Load checkpoint state and parse request constraints.
        2. Iterate scrape cycles until target quality-passed review count is met or cycle cap is hit.
        3. Persist raw records, JSONL output, and updated checkpoint state.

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
    all_response_reviews: list[ScrapeGoogleAppStoreReviewResponse] = []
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
            req, selected_sort, discover_result.apps_to_fetch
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

    return ScrapeGoogleAppStoreResponse(
        status="ok",
        reviews=all_response_reviews,
        reviews_count=len(all_response_reviews),
        errors=[ScrapeGoogleAppStoreException(**err) for err in all_errors[:50]],
    )
