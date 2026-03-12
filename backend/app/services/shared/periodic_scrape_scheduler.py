"""Generic periodic scheduler runtime shared by scraper services."""

from __future__ import annotations

from typing import Awaitable, Callable, Generic, TypeVar

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.services.shared.logger import get_logger
from app.services.shared.time_utils import utc_now_iso

logger = get_logger(__name__)

ReqT = TypeVar("ReqT")
RespT = TypeVar("RespT")


class PeriodicScrapeScheduler(Generic[ReqT, RespT]):
    """Encapsulates scheduler state and job controls for one scraper.

    Type parameters:
        ReqT: Provider-specific scrape request type.
        RespT: Provider-specific scheduler response type.

    Attributes:
        _job_id: Unique APScheduler job identifier.
        _runner: Async function that executes one scrape cycle.
        _response_factory: Factory for building status response snapshots.
        _default_request_factory: Factory for default scrape request at startup.
        _scheduler: APScheduler instance (lazy-initialized).
        _active_request: Current scrape request used for scheduled cycles.
        _is_job_running: Whether a scrape cycle is currently executing.
        _last_run_started_at: UTC timestamp of last run start.
        _last_run_finished_at: UTC timestamp of last run completion.
        _last_error: Last exception message from failed runs.
        _active_interval_seconds: Current scheduler interval in seconds.
    """

    def __init__(
        self,
        *,
        job_id: str,
        runner: Callable[[ReqT], Awaitable[None]],
        response_factory: Callable[
            [str, bool, int | None, bool, str | None, str | None, str | None],
            RespT,
        ],
        default_request_factory: Callable[[], ReqT],
    ) -> None:
        """Initialize scheduler with provider-specific callbacks.

        Args:
            job_id: Unique APScheduler job identifier for this provider.
            runner: Async function that executes one scrape cycle.
            response_factory: Factory for building status response snapshots.
            default_request_factory: Factory for default scrape request at startup.
        """
        self._job_id = job_id
        self._runner = runner
        self._response_factory = response_factory
        self._default_request_factory = default_request_factory

        self._scheduler: AsyncIOScheduler | None = None
        self._active_request: ReqT = default_request_factory()
        self._is_job_running = False
        self._last_run_started_at: str | None = None
        self._last_run_finished_at: str | None = None
        self._last_error: str | None = None
        self._active_interval_seconds: int | None = None

        logger.debug("Scheduler initialized", job_id=job_id)

    def _get_scheduler(self) -> AsyncIOScheduler:
        """Lazy-initialize and return APScheduler instance.

        Returns:
            AsyncIOScheduler: Scheduler instance for this provider.
        """

        if self._scheduler is None:
            self._scheduler = AsyncIOScheduler()
        return self._scheduler

    def _snapshot(self, status: str) -> RespT:
        """Build current status response for API endpoints.

        Args:
            status: Human-readable status string (`started`, `stopped`, `running`).

        Returns:
            RespT: Provider-specific status response populated with current state.
        """
        scheduler = self._get_scheduler()
        active = bool(scheduler.running and scheduler.get_job(self._job_id))
        return self._response_factory(
            status,
            active,
            self._active_interval_seconds,
            self._is_job_running,
            self._last_run_started_at,
            self._last_run_finished_at,
            self._last_error,
        )

    async def _execute(self) -> None:
        """Run one scrape cycle and update execution metadata.

        Guards against concurrent execution, tracks timestamps, and captures
        any exceptions without propagating to APScheduler.
        """

        if self._is_job_running:
            logger.debug("Concurrent execution prevented, job already running", job_id=self._job_id)
            return

        self._is_job_running = True
        self._last_run_started_at = utc_now_iso()
        self._last_error = None

        logger.info("Scheduled job started", job_id=self._job_id)

        try:
            await self._runner(self._active_request)
            logger.info("Scheduled job completed", job_id=self._job_id)
        except Exception as exc:  # noqa: BLE001
            self._last_error = str(exc)
            logger.error(
                "Scheduled job failed",
                job_id=self._job_id,
                error_type=type(exc).__name__,
                error_message=str(exc),
                exc_info=True,
            )
        finally:
            self._last_run_finished_at = utc_now_iso()
            self._is_job_running = False

    def start(self, req: ReqT, interval_seconds: int) -> RespT:
        """Start or update periodic scheduling with provided request parameters.

        Args:
            req: Scrape request to use for each scheduled cycle.
            interval_seconds: Fixed interval between scheduled executions.

        Returns:
            RespT: Status response reflecting the started state.
        """
        scheduler = self._get_scheduler()
        self._active_request = req
        self._active_interval_seconds = interval_seconds

        logger.info(
            "Scheduler configuration updated",
            job_id=self._job_id,
            interval_seconds=interval_seconds,
        )

        if not scheduler.running:
            scheduler.start()
            logger.info("Scheduler started", job_id=self._job_id)

        scheduler.add_job(
            self._execute,
            trigger=IntervalTrigger(seconds=interval_seconds),
            id=self._job_id,
            replace_existing=True,
            coalesce=True,
            max_instances=1,
        )

        logger.info("Scheduled job added/updated", job_id=self._job_id, interval_seconds=interval_seconds)
        return self._snapshot("started")

    def stop(self) -> RespT:
        """Remove the scheduled job if present.

        Returns:
            RespT: Status response reflecting the stopped state.
        """
        scheduler = self._get_scheduler()
        if scheduler.get_job(self._job_id):
            scheduler.remove_job(self._job_id)
            logger.info("Scheduled job removed", job_id=self._job_id)
        else:
            logger.debug("No job to remove", job_id=self._job_id)
        return self._snapshot("stopped")

    def status(self) -> RespT:
        """Return current scheduler status without modifying state.

        Returns:
            RespT: Status response reflecting current scheduler state.
        """

        return self._snapshot("running")

    def startup(self, *, enabled: bool, interval_seconds: int) -> None:
        """Conditionally start scheduler at application startup.

        Args:
            enabled: Whether to enable scheduling on startup.
            interval_seconds: Interval to use if enabled.
        """
        logger.info(
            "Scheduler startup check",
            job_id=self._job_id,
            enabled=enabled,
            interval_seconds=interval_seconds if enabled else None,
        )

        if enabled:
            self.start(self._default_request_factory(), interval_seconds)

    def shutdown(self) -> None:
        """Stop scheduler and clean up resources at application shutdown."""
        logger.info("Scheduler shutdown initiated", job_id=self._job_id)

        scheduler = self._get_scheduler()
        if scheduler.running:
            scheduler.shutdown(wait=False)
            logger.info("Scheduler shutdown complete", job_id=self._job_id)
