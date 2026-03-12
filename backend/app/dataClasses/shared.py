"""Dataclasses shared across multiple scraper services."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Generic, TypeVar

ReqT = TypeVar("ReqT")
RespT = TypeVar("RespT")
CheckpointRespT = TypeVar("CheckpointRespT")


@dataclass(frozen=True)
class QualityDecision:
    """Quality score output consumed by raw review persistence.

    Attributes:
        score: Numeric quality score (higher is better).
        passed: Whether the review meets quality thresholds for storage.
        reasons: Human-readable list of quality evaluation criteria results.
        version: Quality filter implementation version for compatibility tracking.
    """

    score: int
    passed: bool
    reasons: list[str]
    version: str = "v1"


@dataclass(frozen=True)
class CheckpointModuleApi(Generic[CheckpointRespT]):
    """Provider-facing checkpoint API callables for service modules.

    Attributes:
        load_checkpoint: Load checkpoint payload from persistent store.
        save_checkpoint: Persist checkpoint payload to persistent store.
        reset_checkpoint: Reset checkpoint payload to default state.
        append_raw_reviews: Insert normalized raw review records.
        pending_raw_count: Count pending raw rows awaiting enrichment.
        load_state: Load active scraper state from configured backend.
        save_state: Persist active scraper state to configured backend.
        reset_state: Reset active scraper state in configured backend.
        append_raw_records: Persist raw records when backend supports it.
        get_checkpoint: Build provider response payload from current state.
        reset_checkpoint_summary: Reset state and return summary response.
    """

    load_checkpoint: Callable[[dict[str, Any]], dict[str, Any]]
    save_checkpoint: Callable[[dict[str, Any]], None]
    reset_checkpoint: Callable[[dict[str, Any]], dict[str, Any]]
    append_raw_reviews: Callable[[list[dict[str, Any]]], int]
    pending_raw_count: Callable[[], int]
    load_state: Callable[[], dict[str, Any]]
    save_state: Callable[[dict[str, Any]], None]
    reset_state: Callable[[], dict[str, Any]]
    append_raw_records: Callable[[list[dict[str, Any]]], int]
    get_checkpoint: Callable[[], CheckpointRespT]
    reset_checkpoint_summary: Callable[[], CheckpointRespT]


@dataclass(frozen=True)
class SchedulerModuleApi(Generic[ReqT, RespT]):
    """Provider-facing scheduler API callables for service modules.

    Attributes:
        start_scheduler: Start scheduler for request payload and interval.
        stop_scheduler: Stop current scheduler job.
        scheduler_status: Return current scheduler runtime status.
        scheduler_startup: Run startup routine from environment defaults.
        scheduler_shutdown: Shutdown scheduler process/resources.
    """

    start_scheduler: Callable[[ReqT, int], RespT]
    stop_scheduler: Callable[[], RespT]
    scheduler_status: Callable[[], RespT]
    scheduler_startup: Callable[[], None]
    scheduler_shutdown: Callable[[], None]


@dataclass(frozen=True)
class CheckpointProviderConfig(Generic[CheckpointRespT]):
    """Configuration adapter for building checkpoint runtime by provider key."""

    service_name: str
    checkpoint_key: str
    state_backend: str
    default_scan_terms: list[str]
    checkpoint_model: Any
    raw_model: Any
    session_factory: Callable[[], Any]
    build_default_state: Callable[[], dict[str, Any]]
    build_checkpoint_summary: Callable[[dict[str, Any]], dict[str, Any]]
    load_file_state: Callable[[], dict[str, Any]]
    save_file_state: Callable[[dict[str, Any]], None]
    reset_file_state: Callable[[], dict[str, Any]]
    checkpoint_response_factory: Callable[[dict[str, Any]], CheckpointRespT]
    source_type_default: str
    helpful_vote_keys: tuple[str, ...]
    include_app_review_tokens: bool
    parse_reviewed_at_strings: bool


@dataclass(frozen=True)
class SchedulerProviderConfig(Generic[ReqT, RespT]):
    """Configuration adapter for building scheduler runtime by provider key."""

    service_name: str
    job_id: str
    runner: Callable[[ReqT], Awaitable[None]]
    response_factory: Callable[
        [str, bool, int | None, bool, str | None, str | None, str | None],
        RespT,
    ]
    default_request_factory: Callable[[], ReqT]
    enabled_on_startup: bool
    startup_interval_seconds: int


@dataclass(frozen=True)
class SchedulerProviderAdapter:
    """Adapter used by generic scheduler endpoints to control one provider."""

    parse_scrape_request: Callable[[dict[str, Any]], Any]
    start: Callable[[Any, int], Any]
    stop: Callable[[], Any]
    status: Callable[[], Any]
    startup: Callable[[], None]
    shutdown: Callable[[], None]
