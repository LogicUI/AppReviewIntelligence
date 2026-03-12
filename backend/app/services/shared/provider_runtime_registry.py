"""Provider adapter registry for shared checkpoint and scheduler runtimes."""

from __future__ import annotations

from typing import Any

from app.dataClasses.shared import CheckpointProviderConfig, SchedulerProviderConfig
from app.services.shared.checkpoint_runtime import CheckpointRuntime
from app.services.shared.configured_periodic_scrape_scheduler import (
    ConfiguredPeriodicScrapeScheduler,
)


def build_checkpoint_runtime(service_name: str) -> CheckpointRuntime[Any]:
    """Build checkpoint runtime for provider key.

    Args:
        service_name: Provider key (`google_play`, `apple`, or `reddit`).

    Returns:
        CheckpointRuntime[Any]: Configured shared checkpoint runtime.

    Raises:
        ValueError: If provider key is unknown.
    """

    normalized = _normalize_provider_name(service_name)

    if normalized == "google_play":
        return CheckpointRuntime.from_provider_config(_google_checkpoint_config())
    if normalized == "apple":
        return CheckpointRuntime.from_provider_config(_apple_checkpoint_config())
    if normalized == "reddit":
        return CheckpointRuntime.from_provider_config(_reddit_checkpoint_config())

    raise ValueError(f"Unknown checkpoint provider: {service_name}")


def build_scheduler_runtime(service_name: str) -> ConfiguredPeriodicScrapeScheduler[Any, Any]:
    """Build scheduler runtime for provider key.

    Args:
        service_name: Provider key (`google_play`, `apple`, or `reddit`).

    Returns:
        ConfiguredPeriodicScrapeScheduler[Any, Any]: Configured scheduler runtime.

    Raises:
        ValueError: If provider key is unknown.
    """

    normalized = _normalize_provider_name(service_name)

    if normalized == "google_play":
        config = _google_scheduler_config()
    elif normalized == "apple":
        config = _apple_scheduler_config()
    elif normalized == "reddit":
        config = _reddit_scheduler_config()
    else:
        raise ValueError(f"Unknown scheduler provider: {service_name}")

    return ConfiguredPeriodicScrapeScheduler(
        job_id=config.job_id,
        runner=config.runner,
        response_factory=config.response_factory,
        default_request_factory=config.default_request_factory,
        enabled_on_startup=config.enabled_on_startup,
        startup_interval_seconds=config.startup_interval_seconds,
    )


def _normalize_provider_name(service_name: str) -> str:
    """Normalize provider aliases to canonical keys."""

    normalized = service_name.strip().lower()
    if normalized == "apple_app_store":
        return "apple"
    return normalized


def _google_checkpoint_config() -> CheckpointProviderConfig[Any]:
    """Build Google Play checkpoint provider config."""

    from app.config import CHECKPOINT_KEY, DEFAULT_SCAN_TERMS, STATE_BACKEND
    from app.repository.googleplayreviewstore import (
        GooglePlayReviewRaw,
        GooglePlayScrapeCheckpoint,
        session_factory,
    )
    from app.pydanticSchemas.google_play.response import ScrapeGoogleAppStoreCheckpointResponse
    from app.services.google_play_service.file_state_store import (
        build_checkpoint_summary,
        build_default_state,
        load_state,
        reset_state,
        save_state,
    )

    return CheckpointProviderConfig(
        service_name="google_play",
        checkpoint_key=CHECKPOINT_KEY,
        state_backend=STATE_BACKEND,
        default_scan_terms=DEFAULT_SCAN_TERMS,
        checkpoint_model=GooglePlayScrapeCheckpoint,
        raw_model=GooglePlayReviewRaw,
        session_factory=session_factory,
        build_default_state=build_default_state,
        build_checkpoint_summary=build_checkpoint_summary,
        load_file_state=load_state,
        save_file_state=save_state,
        reset_file_state=reset_state,
        checkpoint_response_factory=lambda payload: ScrapeGoogleAppStoreCheckpointResponse(**payload),
        source_type_default="playstore",
        helpful_vote_keys=("thumbsUpCount", "thumbs_up_count", "helpfulCount"),
        include_app_review_tokens=True,
        parse_reviewed_at_strings=False,
    )


def _apple_checkpoint_config() -> CheckpointProviderConfig[Any]:
    """Build Apple App Store checkpoint provider config."""

    from app.config import APPLE_CHECKPOINT_KEY, APPLE_STATE_BACKEND, DEFAULT_SCAN_TERMS
    from app.repository.appleappstorereviewstore import (
        AppleAppStoreReviewRaw,
        AppleAppStoreScrapeCheckpoint,
        session_factory,
    )
    from app.pydanticSchemas.apple_app_store.response import ScrapeAppleAppStoreCheckpointResponse
    from app.services.apple_app_store_service.file_state_store import (
        build_checkpoint_summary,
        build_default_state,
        load_state,
        reset_state,
        save_state,
    )

    return CheckpointProviderConfig(
        service_name="apple",
        checkpoint_key=APPLE_CHECKPOINT_KEY,
        state_backend=APPLE_STATE_BACKEND,
        default_scan_terms=DEFAULT_SCAN_TERMS,
        checkpoint_model=AppleAppStoreScrapeCheckpoint,
        raw_model=AppleAppStoreReviewRaw,
        session_factory=session_factory,
        build_default_state=build_default_state,
        build_checkpoint_summary=build_checkpoint_summary,
        load_file_state=load_state,
        save_file_state=save_state,
        reset_file_state=reset_state,
        checkpoint_response_factory=lambda payload: ScrapeAppleAppStoreCheckpointResponse(**payload),
        source_type_default="apple_app_store",
        helpful_vote_keys=("voteCount", "helpfulCount", "thumbsUpCount", "thumbs_up_count"),
        include_app_review_tokens=False,
        parse_reviewed_at_strings=True,
    )


def _reddit_checkpoint_config() -> CheckpointProviderConfig[Any]:
    """Build Reddit checkpoint provider config."""

    from app.config import DEFAULT_SCAN_TERMS, REDDIT_CHECKPOINT_KEY, REDDIT_STATE_BACKEND
    from app.repository.redditreviewstore import (
        RedditReviewRaw,
        RedditScrapeCheckpoint,
        session_factory,
    )
    from app.pydanticSchemas.reddit.response import ScrapeRedditCheckpointResponse
    from app.services.reddit_service.file_state_store import (
        build_checkpoint_summary,
        build_default_state,
        load_state,
        reset_state,
        save_state,
    )

    return CheckpointProviderConfig(
        service_name="reddit",
        checkpoint_key=REDDIT_CHECKPOINT_KEY,
        state_backend=REDDIT_STATE_BACKEND,
        default_scan_terms=DEFAULT_SCAN_TERMS,
        checkpoint_model=RedditScrapeCheckpoint,
        raw_model=RedditReviewRaw,
        session_factory=session_factory,
        build_default_state=build_default_state,
        build_checkpoint_summary=build_checkpoint_summary,
        load_file_state=load_state,
        save_file_state=save_state,
        reset_file_state=reset_state,
        checkpoint_response_factory=lambda payload: ScrapeRedditCheckpointResponse(**payload),
        source_type_default="reddit",
        helpful_vote_keys=("ups",),
        include_app_review_tokens=True,
        parse_reviewed_at_strings=True,
    )


def _google_scheduler_config() -> SchedulerProviderConfig[Any, Any]:
    """Build Google Play scheduler provider config."""

    from app.config import SCHEDULER_ENABLED_ON_STARTUP, SCHEDULER_INTERVAL_SECONDS
    from app.pydanticSchemas.google_play.request import ScrapeGoogleAppStoreRequest
    from app.pydanticSchemas.google_play.response import GooglePlaySchedulerResponse
    from app.services.google_play_service.play_scrapper_service import run_scrape

    return SchedulerProviderConfig(
        service_name="google_play",
        job_id="google-play-periodic-scrape",
        runner=run_scrape,
        response_factory=lambda status, active, interval_seconds, is_job_running, last_run_started_at, last_run_finished_at, last_error: GooglePlaySchedulerResponse(
            status=status,
            active=active,
            interval_seconds=interval_seconds,
            is_job_running=is_job_running,
            last_run_started_at=last_run_started_at,
            last_run_finished_at=last_run_finished_at,
            last_error=last_error,
        ),
        default_request_factory=ScrapeGoogleAppStoreRequest,
        enabled_on_startup=SCHEDULER_ENABLED_ON_STARTUP,
        startup_interval_seconds=SCHEDULER_INTERVAL_SECONDS,
    )


def _apple_scheduler_config() -> SchedulerProviderConfig[Any, Any]:
    """Build Apple App Store scheduler provider config."""

    from app.config import (
        APPLE_SCHEDULER_ENABLED_ON_STARTUP,
        APPLE_SCHEDULER_INTERVAL_SECONDS,
    )
    from app.pydanticSchemas.apple_app_store.request import ScrapeAppleAppStoreRequest
    from app.pydanticSchemas.apple_app_store.response import AppleAppStoreSchedulerResponse
    from app.services.apple_app_store_service.apple_scrapper_service import run_scrape

    return SchedulerProviderConfig(
        service_name="apple",
        job_id="apple-app-store-periodic-scrape",
        runner=run_scrape,
        response_factory=lambda status, active, interval_seconds, is_job_running, last_run_started_at, last_run_finished_at, last_error: AppleAppStoreSchedulerResponse(
            status=status,
            active=active,
            interval_seconds=interval_seconds,
            is_job_running=is_job_running,
            last_run_started_at=last_run_started_at,
            last_run_finished_at=last_run_finished_at,
            last_error=last_error,
        ),
        default_request_factory=ScrapeAppleAppStoreRequest,
        enabled_on_startup=APPLE_SCHEDULER_ENABLED_ON_STARTUP,
        startup_interval_seconds=APPLE_SCHEDULER_INTERVAL_SECONDS,
    )


def _reddit_scheduler_config() -> SchedulerProviderConfig[Any, Any]:
    """Build Reddit scheduler provider config."""

    from app.config import REDDIT_SCHEDULER_ENABLED_ON_STARTUP, REDDIT_SCHEDULER_INTERVAL_SECONDS
    from app.pydanticSchemas.reddit.request import ScrapeRedditRequest
    from app.pydanticSchemas.reddit.response import RedditSchedulerResponse
    from app.services.reddit_service.scrapper_service import run_scrape

    return SchedulerProviderConfig(
        service_name="reddit",
        job_id="reddit-periodic-scrape",
        runner=run_scrape,
        response_factory=lambda status, active, interval_seconds, is_job_running, last_run_started_at, last_run_finished_at, last_error: RedditSchedulerResponse(
            status=status,
            active=active,
            interval_seconds=interval_seconds,
            is_job_running=is_job_running,
            last_run_started_at=last_run_started_at,
            last_run_finished_at=last_run_finished_at,
            last_error=last_error,
        ),
        default_request_factory=ScrapeRedditRequest,
        enabled_on_startup=REDDIT_SCHEDULER_ENABLED_ON_STARTUP,
        startup_interval_seconds=REDDIT_SCHEDULER_INTERVAL_SECONDS,
    )
