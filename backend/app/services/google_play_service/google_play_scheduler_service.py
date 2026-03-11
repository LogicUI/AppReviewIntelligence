"""Periodic scheduler controls for running Google Play scraping continuously."""

from __future__ import annotations

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.config import SCHEDULER_ENABLED_ON_STARTUP, SCHEDULER_INTERVAL_SECONDS
from app.schemas.google_play.request import ScrapeGoogleAppStoreRequest
from app.schemas.google_play.response import GooglePlaySchedulerResponse
from app.services.google_play_service.play_scrapper_service import run_scrape
from app.services.google_play_service.time_utils import utc_now_iso

_JOB_ID = "google-play-periodic-scrape"
_scheduler: AsyncIOScheduler | None = None
_active_request: ScrapeGoogleAppStoreRequest = ScrapeGoogleAppStoreRequest()
_is_job_running = False
_last_run_started_at: str | None = None
_last_run_finished_at: str | None = None
_last_error: str | None = None
_active_interval_seconds: int | None = None


async def _execute_scheduled_scrape() -> None:
    """Run one scheduled scrape cycle with overlap protection and error capture.

    This function is the APScheduler job target. It guards against overlapping
    executions, records start/finish timestamps, and stores the latest runtime
    error in memory for status introspection.
    """

    global _is_job_running, _last_error, _last_run_started_at, _last_run_finished_at
    if _is_job_running:
        return
    _is_job_running = True
    _last_run_started_at = utc_now_iso()
    _last_error = None
    try:
        await run_scrape(_active_request)
    except Exception as exc:  # noqa: BLE001
        _last_error = str(exc)
    finally:
        _last_run_finished_at = utc_now_iso()
        _is_job_running = False


def _get_scheduler() -> AsyncIOScheduler:
    """Return process-wide scheduler singleton, creating it on first access.

    Returns:
        AsyncIOScheduler: Lazily initialized scheduler instance used for all
            Google Play periodic job operations.
    """

    global _scheduler
    if _scheduler is None:
        _scheduler = AsyncIOScheduler()
    return _scheduler


def _snapshot(status: str) -> GooglePlaySchedulerResponse:
    """Build response payload from current scheduler runtime state.

    Args:
        status: Human-readable status string to include in response.

    Returns:
        GooglePlaySchedulerResponse: Runtime snapshot including active flag,
        interval, job execution timestamps, and last error message.
    """

    scheduler = _get_scheduler()
    active = bool(scheduler.running and scheduler.get_job(_JOB_ID))
    return GooglePlaySchedulerResponse(
        status=status,
        active=active,
        interval_seconds=_active_interval_seconds,
        is_job_running=_is_job_running,
        last_run_started_at=_last_run_started_at,
        last_run_finished_at=_last_run_finished_at,
        last_error=_last_error,
    )


def start_scheduler(req: ScrapeGoogleAppStoreRequest, interval_seconds: int) -> GooglePlaySchedulerResponse:
    """Start or replace periodic scrape job with provided runtime config.

    Args:
        req: Scrape parameters reused by each scheduled execution.
        interval_seconds: Fixed interval between scheduled runs.

    Returns:
        GooglePlaySchedulerResponse: Updated scheduler status after start.
    """

    global _active_request, _active_interval_seconds
    scheduler = _get_scheduler()
    _active_request = req
    _active_interval_seconds = interval_seconds

    if not scheduler.running:
        scheduler.start()

    scheduler.add_job(
        _execute_scheduled_scrape,
        trigger=IntervalTrigger(seconds=interval_seconds),
        id=_JOB_ID,
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    return _snapshot(status="started")


def stop_scheduler() -> GooglePlaySchedulerResponse:
    """Stop periodic scrape job while keeping scheduler process initialized.

    Returns:
        GooglePlaySchedulerResponse: Updated scheduler status after stop.
    """

    scheduler = _get_scheduler()
    if scheduler.get_job(_JOB_ID):
        scheduler.remove_job(_JOB_ID)
    return _snapshot(status="stopped")


def scheduler_status() -> GooglePlaySchedulerResponse:
    """Return current scheduler runtime status snapshot.

    Returns:
        GooglePlaySchedulerResponse: Current scheduler state and last run
        metadata suitable for API responses.
    """

    return _snapshot(status="running")


def scheduler_startup() -> None:
    """Optionally start scheduler from environment defaults at app startup.

    Side Effects:
        Starts periodic scraping automatically when
        `GOOGLE_PLAY_SCHEDULER_ENABLED=true`.
    """

    if SCHEDULER_ENABLED_ON_STARTUP:
        start_scheduler(ScrapeGoogleAppStoreRequest(), SCHEDULER_INTERVAL_SECONDS)


def scheduler_shutdown() -> None:
    """Shutdown scheduler process cleanly during FastAPI shutdown.

    Side Effects:
        Stops scheduler workers without waiting for current sleep cycle.
    """

    scheduler = _get_scheduler()
    if scheduler.running:
        scheduler.shutdown(wait=False)

