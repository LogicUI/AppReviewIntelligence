"""Response schemas for Apple App Store scheduler and control endpoints."""

from pydantic import BaseModel


class AppleAppStoreSchedulerResponse(BaseModel):
    """Scheduler status payload returned by start/stop/status endpoints.

    Attributes:
        status: Human-readable scheduler state (`started`, `stopped`, `running`).
        active: Whether periodic scheduling is currently enabled.
        interval_seconds: Active scheduler interval in seconds, when available.
        is_job_running: Whether a scrape cycle is currently executing.
        last_run_started_at: UTC timestamp of last scheduled run start.
        last_run_finished_at: UTC timestamp of last scheduled run completion.
        last_error: Last runtime error string, if the scheduled run failed.
    """

    status: str
    active: bool
    interval_seconds: int | None
    is_job_running: bool
    last_run_started_at: str | None
    last_run_finished_at: str | None
    last_error: str | None
