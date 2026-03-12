"""Response schemas for generic scraper scheduler endpoints."""

from pydantic import BaseModel


class ScraperSchedulerResponse(BaseModel):
    """Normalized scheduler status payload for any scraper provider.

    Attributes:
        provider: Provider identifier (for example 'google_play', 'apple_app_store', 'reddit').
        status: Human-readable scheduler state (`started`, `stopped`, `running`).
        active: Whether periodic scheduling is currently enabled.
        interval_seconds: Active scheduler interval in seconds, when available.
        is_job_running: Whether a scrape cycle is currently executing.
        last_run_started_at: UTC timestamp of last scheduled run start.
        last_run_finished_at: UTC timestamp of last scheduled run completion.
        last_error: Last runtime error string, if the scheduled run failed.
    """

    provider: str
    status: str
    active: bool
    interval_seconds: int | None
    is_job_running: bool
    last_run_started_at: str | None
    last_run_finished_at: str | None
    last_error: str | None


class SchedulerProvidersResponse(BaseModel):
    """Registered scheduler provider names.

    Attributes:
        providers: List of provider identifiers currently registered in the
            scheduler registry service.
    """

    providers: list[str]
