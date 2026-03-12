"""Core business logic for Reddit scraping and checkpoint updates."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import json
from typing import Any
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

from fastapi import HTTPException

from app.config import DEFAULT_EXCLUDED_APP_IDS, DEFAULT_SCAN_TERMS
from app.dataClasses.reddit import (
    AppFetchTask,
    ApplyFetchResults,
    AppReviewFetchResult,
    DiscoverAppsResult,
    ExclusionFilters,
)
from app.pydanticSchemas.reddit.exception import ScrapeRedditException
from app.pydanticSchemas.reddit.request import ScrapeRedditRequest
from app.pydanticSchemas.reddit.response import ScrapeRedditResponse, ScrapeRedditReviewResponse
from app.services.reddit_service.checkpoint_service import (
    append_raw_records,
    append_reviews,
    load_state,
    save_state,
)
from app.services.shared.quality_filter_service import evaluate_review_quality
from app.services.shared.time_utils import utc_now_iso

APP_FEEDBACK_EXPERIENCE_SIGNALS = {
    "i use",
    "i've used",
    "i have used",
    "after update",
    "since update",
    "feature",
    "bug",
    "crash",
    "issue",
    "problem",
    "doesn't work",
    "doesnt work",
    "slow",
    "lag",
    "sync",
    "login",
    "subscription",
    "premium",
    "paywall",
    "notification",
    "ui",
    "ux",
    "workflow",
}

APP_FEEDBACK_SUBJECT_SIGNALS = {
    "app",
    "tool",
    "product",
    "android",
    "ios",
    "version",
    "update",
}

NON_FEEDBACK_PATTERNS = (
    "looking for",
    "any app",
    "recommend",
    "suggestion",
    "alternatives to",
    "weekly thread",
    "megathread",
    "hiring",
)

APP_OR_SAAS_SIGNALS = {
    "app",
    "saas",
    "software",
    "platform",
    "tool",
    "tools",
    "startup",
    "product",
}


def _load_raw_json(url: str) -> Any:
    req = Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; app-intelligence/1.0)"},
    )
    with urlopen(req, timeout=20) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8"))


def _load_json(url: str) -> dict[str, Any]:
    payload = _load_raw_json(url)
    if isinstance(payload, dict):
        return payload
    return {}


def _get_scan_terms(state: dict[str, Any]) -> list[str]:
    """Return shared default scan terms and keep checkpoint state synchronized.

    Reddit discovery is intentionally aligned with Apple/Google by using
    `DEFAULT_SCAN_TERMS` as the single source of truth.
    """

    terms = list(DEFAULT_SCAN_TERMS)
    # Keep persisted checkpoint terms aligned with the shared global defaults.
    state["scan_terms"] = terms
    return terms


def _effective_scan_terms(req: ScrapeRedditRequest, state: dict[str, Any]) -> list[str]:
    if req.discovery_terms:
        cleaned = [term.strip() for term in req.discovery_terms if term.strip()]
        return cleaned or _get_scan_terms(state)
    return _get_scan_terms(state)


def _build_exclusions(req: ScrapeRedditRequest) -> ExclusionFilters:
    excluded_ids = set(DEFAULT_EXCLUDED_APP_IDS)
    excluded_ids.update(app_id.strip() for app_id in req.exclude_app_ids if app_id.strip())
    excluded_keywords = [kw.strip().lower() for kw in req.exclude_app_name_keywords if kw.strip()]
    return ExclusionFilters(
        excluded_app_ids=excluded_ids,
        excluded_app_name_keywords=excluded_keywords,
    )


def _parse_sort_or_400(sort_name: str) -> str:
    normalized = sort_name.strip().upper()
    if normalized in {"NEWEST", "NEW", "MOST_RECENT"}:
        return "new"
    if normalized == "HOT":
        return "hot"
    if normalized == "TOP":
        return "top"
    raise HTTPException(status_code=400, detail="Invalid sort for Reddit. Use NEWEST, HOT, or TOP.")


def _search_subreddits(*, scan_term: str, limit: int) -> list[dict[str, Any]]:
    url = f"https://www.reddit.com/subreddits/search.json?q={quote_plus(scan_term)}&limit={limit}"
    payload = _load_json(url)
    children = payload.get("data", {}).get("children", [])
    if not isinstance(children, list):
        return []
    return children


def _is_app_or_saas_subreddit(subreddit: str, title: str, description: str) -> bool:
    """Return True when subreddit metadata indicates app/SaaS focus."""

    haystack = f"{subreddit} {title} {description}".strip().lower()
    if not haystack:
        return False
    return any(signal in haystack for signal in APP_OR_SAAS_SIGNALS)


async def _discover_apps(
    req: ScrapeRedditRequest,
    state: dict[str, Any],
    scan_terms: list[str],
    seen_app_ids: set[str],
    completed_apps: set[str],
    excluded_app_ids: set[str],
    excluded_app_name_keywords: list[str],
) -> DiscoverAppsResult:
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
            sub_rows = await asyncio.to_thread(_search_subreddits, scan_term=scan_term, limit=req.apps_per_term)
        except Exception as exc:  # noqa: BLE001
            errors.append({"stage": "search", "query": scan_term, "error": str(exc)})
            continue

        for row in sub_rows:
            data = row.get("data") if isinstance(row, dict) else None
            if not isinstance(data, dict):
                continue
            subreddit = str(data.get("display_name") or "").strip()
            if not subreddit:
                continue
            subreddit_title = str(data.get("title") or subreddit)
            subreddit_description = str(data.get("public_description") or "")
            subreddit_lc = subreddit.lower()
            title_lc = subreddit_title.lower()

            if subreddit in excluded_app_ids:
                continue
            if any(keyword in subreddit_lc or keyword in title_lc for keyword in excluded_app_name_keywords):
                continue
            if not _is_app_or_saas_subreddit(subreddit, subreddit_title, subreddit_description):
                continue
            if subreddit not in seen_app_ids:
                seen_app_ids.add(subreddit)
                new_apps += 1
            if subreddit in completed_apps:
                continue

            after = state["app_review_tokens"].get(subreddit)
            apps_to_fetch.append(
                AppFetchTask(
                    subreddit=subreddit,
                    subreddit_title=subreddit_title,
                    scan_term=scan_term,
                    after=after,
                )
            )

    return DiscoverAppsResult(
        apps_to_fetch=apps_to_fetch,
        touched_scan_terms=touched_scan_terms,
        new_apps=new_apps,
        errors=errors,
    )


def _fetch_subreddit_page(*, subreddit: str, sort_path: str, limit: int, after: str | None) -> tuple[list[dict[str, Any]], str | None]:
    base = f"https://www.reddit.com/r/{quote_plus(subreddit)}/{sort_path}.json?limit={limit}"
    if after:
        base += f"&after={quote_plus(after)}"
    payload = _load_json(base)
    data = payload.get("data", {})
    children = data.get("children", []) if isinstance(data, dict) else []
    next_after = data.get("after") if isinstance(data, dict) else None
    if not isinstance(children, list):
        return [], None
    return children, next_after if isinstance(next_after, str) else None


def _fetch_post_comments(*, permalink: str, limit: int) -> list[dict[str, Any]]:
    """Fetch and flatten post comments from Reddit listing JSON."""

    url = f"https://www.reddit.com{permalink}.json?limit={limit}&depth=2&sort=top"
    payload = _load_raw_json(url)
    if not isinstance(payload, list) or len(payload) < 2:
        return []

    comments_listing = payload[1]
    if not isinstance(comments_listing, dict):
        return []
    data = comments_listing.get("data", {})
    children = data.get("children", []) if isinstance(data, dict) else []
    if not isinstance(children, list):
        return []

    out: list[dict[str, Any]] = []

    def _walk(nodes: list[dict[str, Any]]) -> None:
        for node in nodes:
            if not isinstance(node, dict) or node.get("kind") != "t1":
                continue
            comment = node.get("data")
            if not isinstance(comment, dict):
                continue
            out.append(comment)
            if len(out) >= limit:
                return
            replies = comment.get("replies")
            if isinstance(replies, dict):
                reply_data = replies.get("data", {})
                reply_children = reply_data.get("children", []) if isinstance(reply_data, dict) else []
                if isinstance(reply_children, list) and reply_children:
                    _walk(reply_children)
                    if len(out) >= limit:
                        return

    _walk(children)
    return out[:limit]


def _is_app_feedback_candidate(title: str, body: str) -> bool:
    """Return True when a Reddit post resembles concrete app feedback.

    This keeps Reddit rows closer to app-review style content and filters out
    generic discussion/recommendation threads.
    """

    merged = (title + "\n\n" + body).strip().lower()
    if len(merged) < 20:
        return False

    if any(pattern in merged for pattern in NON_FEEDBACK_PATTERNS):
        return False

    has_experience_signal = any(signal in merged for signal in APP_FEEDBACK_EXPERIENCE_SIGNALS)
    has_subject_signal = any(signal in merged for signal in APP_FEEDBACK_SUBJECT_SIGNALS)

    # Allow longer explanatory posts with explicit app/product context.
    if has_subject_signal and len(merged) >= 120:
        return True
    return has_experience_signal and has_subject_signal


async def fetch_reviews_for_app(
    app_id: str,
    app_name: str,
    scan_term: str,
    req: ScrapeRedditRequest,
    selected_sort: str,
    start_cursor: str | None,
) -> AppReviewFetchResult:
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    cursor = start_cursor
    pages_done = 0

    for _ in range(req.review_pages_per_app):
        try:
            children, next_cursor = await asyncio.to_thread(
                _fetch_subreddit_page,
                subreddit=app_id,
                sort_path=selected_sort,
                limit=req.review_batch_size,
                after=cursor,
            )
        except Exception as exc:  # noqa: BLE001
            errors.append({"stage": "reviews", "appId": app_id, "error": str(exc)})
            break

        page_rows: list[dict[str, Any]] = []
        for child in children:
            data = child.get("data") if isinstance(child, dict) else None
            if not isinstance(data, dict):
                continue
            post_id = str(data.get("id") or "").strip()
            if not post_id:
                continue
            post_title = str(data.get("title") or "").strip()
            permalink = str(data.get("permalink") or "").strip()
            if not permalink:
                continue

            try:
                comments = await asyncio.to_thread(
                    _fetch_post_comments,
                    permalink=permalink,
                    limit=req.review_batch_size,
                )
            except Exception as exc:  # noqa: BLE001
                errors.append({"stage": "comments", "appId": app_id, "error": str(exc)})
                continue

            for comment in comments:
                comment_id = str(comment.get("name") or f"t1_{comment.get('id') or ''}").strip()
                if not comment_id:
                    continue
                comment_body = str(comment.get("body") or "").strip()
                if not comment_body:
                    continue
                if not _is_app_feedback_candidate(post_title, comment_body):
                    continue

                created = comment.get("created_utc")
                created_iso = None
                if isinstance(created, (int, float)):
                    created_iso = datetime.fromtimestamp(float(created), tz=UTC).isoformat()

                page_rows.append(
                    {
                        "reviewId": comment_id,
                        "content": comment_body,
                        "score": comment.get("score"),
                        "at": created_iso,
                        "title": post_title,
                        "author": comment.get("author"),
                        "subreddit": data.get("subreddit"),
                        "permalink": comment.get("permalink"),
                        "ups": comment.get("ups"),
                        "num_comments": data.get("num_comments"),
                        "postId": post_id,
                    }
                )

        rows.extend(page_rows)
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
    req: ScrapeRedditRequest,
    selected_sort: str,
    apps_to_fetch: list[AppFetchTask],
) -> list[AppReviewFetchResult]:
    if req.max_concurrency < 1:
        raise HTTPException(status_code=400, detail="max_concurrency must be >= 1")

    sem = asyncio.Semaphore(req.max_concurrency)

    async def _run_with_limit(item: AppFetchTask) -> AppReviewFetchResult:
        async with sem:
            return await fetch_reviews_for_app(
                item.subreddit,
                item.subreddit_title,
                item.scan_term,
                req,
                selected_sort,
                item.after,
            )

    return await asyncio.gather(*(_run_with_limit(item) for item in apps_to_fetch))


def _apply_fetch_results(
    state: dict[str, Any],
    results: list[AppReviewFetchResult],
    seen_review_ids: set[str],
    completed_apps: set[str],
) -> ApplyFetchResults:
    processed_apps = 0
    new_reviews = 0
    output_lines: list[str] = []
    response_reviews: list[ScrapeRedditReviewResponse] = []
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
            state["app_review_tokens"][result.app_id] = result.next_cursor

        for item in result.rows:
            review_id = item.get("reviewId")
            if not review_id or review_id in seen_review_ids:
                continue
            seen_review_ids.add(review_id)
            quality = evaluate_review_quality(str(item.get("content") or ""), item.get("ups"))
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
                    ScrapeRedditReviewResponse(
                        appId=result.app_id,
                        appName=result.app_name,
                        review=item,
                    )
                )
            permalink = str(item.get("permalink") or "")
            raw_records.append(
                {
                    "review_id": review_id,
                    "app_id": result.app_id,
                    "app_name": result.app_name,
                    "scan_term": result.query,
                    "source_type": "reddit",
                    "source_name": result.app_name,
                    "url": f"https://www.reddit.com{permalink}" if permalink else None,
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
    state["seen_app_ids"] = sorted(seen_app_ids)
    state["seen_review_ids"] = sorted(seen_review_ids)
    state["completed_apps"] = sorted(completed_apps)
    state["last_run_at"] = utc_now_iso()


async def run_scrape(req: ScrapeRedditRequest) -> ScrapeRedditResponse:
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
    all_response_reviews: list[ScrapeRedditReviewResponse] = []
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

        fetch_results = await _fetch_all_reviews(req, selected_sort, discover_result.apps_to_fetch)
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

    return ScrapeRedditResponse(
        status="ok",
        reviews=all_response_reviews,
        reviews_count=len(all_response_reviews),
        errors=[ScrapeRedditException(**err) for err in all_errors[:50]],
    )
