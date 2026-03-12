"""Provider-configured scheduler wrapper built on PeriodicScrapeScheduler."""

from __future__ import annotations

from typing import Awaitable, Callable, Generic, TypeVar

from app.dataClasses.shared import SchedulerModuleApi
from app.services.shared.periodic_scrape_scheduler import PeriodicScrapeScheduler

ReqT = TypeVar("ReqT")
RespT = TypeVar("RespT")


class ConfiguredPeriodicScrapeScheduler(Generic[ReqT, RespT]):
    """Wrap a periodic scheduler with provider-specific startup defaults.

    This class reduces provider scheduler files to simple configuration and
    namespace binding while preserving the existing start/stop/status API.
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
        enabled_on_startup: bool,
        startup_interval_seconds: int,
    ) -> None:
        """Initialize runtime wrapper with static provider scheduler settings.

        Args:
            job_id: APScheduler job identifier.
            runner: Async callable that executes one scrape run.
            response_factory: Factory that builds provider scheduler responses.
            default_request_factory: Callable that builds default request payload.
            enabled_on_startup: Whether scheduler should auto-start on startup.
            startup_interval_seconds: Startup interval in seconds.
        """

        self._runtime = PeriodicScrapeScheduler[ReqT, RespT](
            job_id=job_id,
            runner=runner,
            response_factory=response_factory,
            default_request_factory=default_request_factory,
        )
        self._enabled_on_startup = enabled_on_startup
        self._startup_interval_seconds = startup_interval_seconds

    def start_scheduler(self, req: ReqT, interval_seconds: int) -> RespT:
        """Start or replace periodic scrape job with provided runtime config."""

        return self._runtime.start(req, interval_seconds)

    def stop_scheduler(self) -> RespT:
        """Stop periodic scrape job while keeping scheduler initialized."""

        return self._runtime.stop()

    def scheduler_status(self) -> RespT:
        """Return current scheduler runtime status snapshot."""

        return self._runtime.status()

    def scheduler_startup(self) -> None:
        """Conditionally start scheduler with configured startup settings."""

        self._runtime.startup(
            enabled=self._enabled_on_startup,
            interval_seconds=self._startup_interval_seconds,
        )

    def scheduler_shutdown(self) -> None:
        """Shutdown scheduler process and clean up resources."""

        self._runtime.shutdown()

    def module_api(self) -> SchedulerModuleApi[ReqT, RespT]:
        """Build provider-facing scheduler API callables."""

        return SchedulerModuleApi(
            start_scheduler=self.start_scheduler,
            stop_scheduler=self.stop_scheduler,
            scheduler_status=self.scheduler_status,
            scheduler_startup=self.scheduler_startup,
            scheduler_shutdown=self.scheduler_shutdown,
        )

    def bind_module_api(self, namespace: dict[str, object]) -> None:
        """Bind scheduler API callables into a module namespace."""

        api = self.module_api()
        namespace["start_scheduler"] = api.start_scheduler
        namespace["stop_scheduler"] = api.stop_scheduler
        namespace["scheduler_status"] = api.scheduler_status
        namespace["scheduler_startup"] = api.scheduler_startup
        namespace["scheduler_shutdown"] = api.scheduler_shutdown
