"""Unit tests for core logic in `app.services.google_play_service`.

These tests validate pure business logic with controlled mocks for network and
filesystem boundaries, so they run fast and deterministically.
"""

from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException
from google_play_scraper import Sort
from google_play_scraper.features.reviews import _ContinuationToken

from app.dataClasses.google_play import AppReviewFetchResult
from app.pydanticSchemas.google_play.request import ScrapeGoogleAppStoreRequest
from app.pydanticSchemas.google_play.response import (
    ScrapeGoogleAppStoreCheckpointResponse,
    ScrapeGoogleAppStoreReviewResponse,
    ScrapeGoogleAppStoreResponse,
)
from app.services.google_play_service import checkpoint_service as checkpoint_svc
from app.services.google_play_service import play_scrapper_service as svc


def _token(value: str = "tok") -> _ContinuationToken:
    """Create a continuation token object for tests."""

    return _ContinuationToken(
        token=value,
        lang="en",
        country="us",
        sort=Sort.NEWEST,
        count=10,
        filter_score_with=None,
        filter_device_with=None,
    )


def test_token_roundtrip_json_conversion() -> None:
    """Validate continuation-token roundtrip conversion.

    This test verifies that:
    - service token serialization keeps required fields,
    - deserialization rebuilds a usable `_ContinuationToken`,
    - core attributes remain unchanged after a full roundtrip.
    """

    original = _token("abc123")
    raw = svc.token_to_json(original)
    restored = svc.token_from_json(raw)

    assert raw is not None
    assert raw["token"] == "abc123"
    assert restored is not None
    assert restored.token == "abc123"
    assert restored.lang == "en"
    assert restored.country == "us"


def test_parse_sort_or_400_valid_and_invalid() -> None:
    """Verify sort parsing success and API-grade failure behavior.

    This test ensures:
    - valid input maps to the expected `Sort` enum value,
    - invalid input raises `HTTPException` with status code 400,
    - error detail clearly indicates sort validation failure.
    """

    assert svc._parse_sort_or_400("newest") == Sort.NEWEST

    with pytest.raises(HTTPException) as exc:
        svc._parse_sort_or_400("not-a-valid-sort")

    assert exc.value.status_code == 400
    assert "Invalid sort" in exc.value.detail


def test_get_scan_terms_uses_default_when_missing() -> None:
    """Ensure scan-term bootstrap behavior when checkpoint is incomplete.

    This test confirms `_get_scan_terms`:
    - returns a non-empty internal scan list,
    - mutates state to persist that scan list for subsequent calls.
    """

    state: dict[str, object] = {}
    terms = svc._get_scan_terms(state)

    assert isinstance(terms, list)
    assert len(terms) > 0
    assert state["scan_terms"] == terms


def test_discover_apps_advances_scan_cursor_and_queues(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test discovery traversal, dedupe accounting, and queue eligibility.

    Scenario:
    - scan starts at a non-zero cursor,
    - search returns a completed app, a resumable app, a new app, and a seen app.

    Expectations:
    - scan cursor rotates and wraps correctly,
    - completed app is counted as discovered but not queued for review fetch,
    - resumable/new apps are queued,
    - non-fatal error list remains empty.
    """

    state = {
        "scan_terms": ["a", "b", "c"],
        "scan_index": 1,
        "app_review_tokens": {"com.keep": svc.token_to_json(_token("resume-token"))},
    }
    seen_app_ids = {"com.seen"}
    completed_apps = {"com.done"}
    req = ScrapeGoogleAppStoreRequest(scan_terms_per_run=2, apps_per_term=5)

    def fake_search(query: str, n_hits: int, lang: str, country: str):
        if query == "b":
            return [{"appId": "com.done"}, {"appId": "com.keep"}]
        if query == "c":
            return [{"appId": "com.new"}, {"appId": "com.seen"}]
        return []

    monkeypatch.setattr(svc, "search", fake_search)

    apps_to_fetch, touched_terms, new_apps, errors = asyncio.run(
        svc._discover_apps(
            req=req,
            state=state,
            scan_terms=state["scan_terms"],
            seen_app_ids=seen_app_ids,
            completed_apps=completed_apps,
            excluded_app_ids=set(),
            excluded_app_name_keywords=[],
        )
    )

    queued_app_ids = [row[0] for row in apps_to_fetch]

    assert touched_terms == ["b", "c"]
    assert state["scan_index"] == 0
    assert "com.done" not in queued_app_ids
    assert "com.keep" in queued_app_ids
    assert "com.new" in queued_app_ids
    assert new_apps == 3
    assert errors == []


def test_fetch_reviews_for_app_paginates_until_cursor_none(monkeypatch: pytest.MonkeyPatch) -> None:
    """Validate per-app pagination loop and stop condition.

    This test checks that `fetch_reviews_for_app`:
    - fetches sequential pages using continuation tokens,
    - accumulates all rows from each page,
    - stops early once `next_cursor` becomes `None`,
    - reports completion and page count accurately.
    """

    req = ScrapeGoogleAppStoreRequest(review_pages_per_app=3, review_batch_size=10)
    first_next = _token("next-1")

    calls: list[_ContinuationToken | None] = []

    def fake_reviews(*args, **kwargs):
        calls.append(kwargs.get("continuation_token"))
        current = kwargs.get("continuation_token")
        if current is None:
            return ([{"reviewId": "r1"}], first_next)
        return ([{"reviewId": "r2"}], None)

    monkeypatch.setattr(svc, "reviews", fake_reviews)

    result = asyncio.run(
        svc.fetch_reviews_for_app(
            app_id="com.app",
            app_name="Test App",
            scan_term="a",
            req=req,
            selected_sort=Sort.NEWEST,
            start_cursor=None,
        )
    )

    assert result.app_id == "com.app"
    assert result.pages_done == 2
    assert result.completed is True
    assert [row["reviewId"] for row in result.rows] == ["r1", "r2"]
    assert calls[0] is None
    assert calls[1] is first_next


def test_fetch_all_reviews_rejects_invalid_concurrency() -> None:
    """Confirm concurrency guardrails for batch review fetching.

    This test verifies `_fetch_all_reviews` rejects invalid runtime settings
    (`max_concurrency < 1`) by raising `HTTPException(400)`.
    """

    req = ScrapeGoogleAppStoreRequest(max_concurrency=1)
    req.max_concurrency = 0

    with pytest.raises(HTTPException) as exc:
        asyncio.run(svc._fetch_all_reviews(req, Sort.NEWEST, []))

    assert exc.value.status_code == 400


def test_apply_fetch_results_updates_state_and_dedupe() -> None:
    """Assert state mutation and review dedupe in result-application phase.

    This test validates `_apply_fetch_results` behavior for mixed outcomes:
    - completed app removes/omits cursor and joins completed set,
    - resumable app stores next cursor,
    - page counters are incremented correctly,
    - duplicate review IDs are filtered,
    - new reviews produce JSONL output lines,
    - task errors are surfaced in returned error list.
    """

    state = {"app_review_pages": {"com.a": 2}, "app_review_tokens": {}}
    seen_review_ids = {"already"}
    completed_apps: set[str] = set()

    results = [
        AppReviewFetchResult(
            app_id="com.a",
            app_name="App A",
            query="a",
            pages_done=1,
            rows=[
                {"reviewId": "already", "content": "good"},
                {
                    "reviewId": "new-1",
                    "content": "I use this app daily for notes and the reminder feature helps my workflow.",
                    "thumbsUpCount": 4,
                },
            ],
            next_cursor=None,
            completed=True,
            errors=[],
        ),
        AppReviewFetchResult(
            app_id="com.b",
            app_name="App B",
            query="b",
            pages_done=2,
            rows=[
                {
                    "reviewId": "new-2",
                    "content": "After update sync is slow and sometimes crashes when opening tasks.",
                    "thumbsUpCount": 2,
                }
            ],
            next_cursor=_token("resume-b"),
            completed=False,
            errors=[{"stage": "reviews", "appId": "com.b", "error": "temporary"}],
        ),
    ]

    processed_apps, new_reviews, output_lines, raw_records, response_reviews, errors = svc._apply_fetch_results(
        state=state,
        results=results,
        seen_review_ids=seen_review_ids,
        completed_apps=completed_apps,
    )

    assert processed_apps == 2
    assert new_reviews == 2
    assert len(output_lines) == 2
    assert len(raw_records) == 2
    assert len(response_reviews) == 2
    assert state["app_review_pages"]["com.a"] == 3
    assert state["app_review_pages"]["com.b"] == 2
    assert "com.a" in completed_apps
    assert state["app_review_tokens"]["com.b"]["token"] == "resume-b"
    assert len(errors) == 1


def test_finalize_state_sorts_and_sets_last_run(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify final state normalization before persistence.

    This test confirms `_finalize_state`:
    - stores app/review/completed sets as sorted lists,
    - writes deterministic `last_run_at` timestamp.
    """

    state: dict[str, object] = {}
    monkeypatch.setattr(svc, "utc_now_iso", lambda: "2026-03-09T00:00:00+00:00")

    svc._finalize_state(
        state=state,
        seen_app_ids={"b", "a"},
        seen_review_ids={"r2", "r1"},
        completed_apps={"com.z", "com.a"},
    )

    assert state["seen_app_ids"] == ["a", "b"]
    assert state["seen_review_ids"] == ["r1", "r2"]
    assert state["completed_apps"] == ["com.a", "com.z"]
    assert state["last_run_at"] == "2026-03-09T00:00:00+00:00"


def test_run_scrape_orchestrates_and_returns_typed_response(monkeypatch: pytest.MonkeyPatch) -> None:
    """Validate high-level orchestration contract of `run_scrape`.

    This test mocks helper boundaries to isolate orchestration logic and checks:
    - helper outputs are composed into response payload correctly,
    - returned object is `ScrapeGoogleAppStoreResponse`,
    - key fields (status and user-facing reviews) are preserved.
    """

    req = ScrapeGoogleAppStoreRequest(scan_terms_per_run=1, apps_per_term=1, max_concurrency=2)

    state = {
        "scan_terms": ["a"],
        "scan_index": 0,
        "seen_app_ids": [],
        "seen_review_ids": [],
        "completed_apps": [],
        "app_review_tokens": {},
        "app_review_pages": {},
        "last_run_at": None,
    }

    async def fake_discover_apps(**kwargs):
        return (["payload"], ["a"], 1, [])

    async def fake_fetch_all_reviews(req, selected_sort, apps_to_fetch):
        return [
            AppReviewFetchResult(
                app_id="com.app",
                app_name="App Name",
                query="a",
                pages_done=1,
                rows=[{"reviewId": "r-1"}],
                next_cursor=None,
                completed=True,
                errors=[],
            )
        ]

    def fake_apply_fetch_results(state, results, seen_review_ids, completed_apps):
        return (
            1,
            1,
            ['{"reviewId":"r-1"}\n'],
            [
                {
                    "review_id": "r-1",
                    "app_id": "com.app",
                    "app_name": "App Name",
                    "scan_term": "a",
                    "source_type": "playstore",
                    "source_name": "App Name",
                    "url": "https://play.google.com/store/apps/details?id=com.app",
                    "title": None,
                    "raw_text": "good",
                    "rating": 5,
                    "reviewed_at": None,
                    "review_payload": {"reviewId": "r-1", "content": "good"},
                }
            ],
            [
                ScrapeGoogleAppStoreReviewResponse(
                    appId="com.app",
                    appName="App Name",
                    review={"reviewId": "r-1", "content": "good"},
                )
            ],
            [],
        )

    monkeypatch.setattr(svc, "load_state", lambda: state)
    monkeypatch.setattr(svc, "_get_scan_terms", lambda s: ["a"])
    monkeypatch.setattr(svc, "_discover_apps", fake_discover_apps)
    monkeypatch.setattr(svc, "_fetch_all_reviews", fake_fetch_all_reviews)
    monkeypatch.setattr(svc, "_apply_fetch_results", fake_apply_fetch_results)
    monkeypatch.setattr(svc, "append_raw_records", lambda records: 1)
    monkeypatch.setattr(svc, "append_reviews", lambda lines: None)
    monkeypatch.setattr(svc, "_finalize_state", lambda s, a, r, c: s.update({"last_run_at": "now"}))
    monkeypatch.setattr(svc, "save_state", lambda s: None)

    response = asyncio.run(svc.run_scrape(req))

    assert isinstance(response, ScrapeGoogleAppStoreResponse)
    assert response.status == "ok"
    assert response.reviews_count == 1
    assert response.reviews[0].appId == "com.app"


def test_get_checkpoint_returns_typed_response(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure checkpoint accessor returns the typed response model.

    This test verifies `get_checkpoint` wraps summarized state into
    `ScrapeGoogleAppStoreCheckpointResponse` with expected values.
    """

    monkeypatch.setattr(checkpoint_svc, "load_state", lambda: {"dummy": True})
    monkeypatch.setattr(
        checkpoint_svc,
        "build_checkpoint_summary",
        lambda _: {
            "scan_index": 5,
            "scan_terms_count": 100,
            "seen_app_count": 80,
            "seen_review_count": 1000,
            "apps_with_review_cursor": 10,
            "completed_app_count": 70,
            "last_run_at": "2026-03-09T00:00:00+00:00",
        },
    )

    checkpoint = checkpoint_svc.get_checkpoint()

    assert isinstance(checkpoint, ScrapeGoogleAppStoreCheckpointResponse)
    assert checkpoint.scan_index == 5
    assert checkpoint.scan_terms_count == 100
