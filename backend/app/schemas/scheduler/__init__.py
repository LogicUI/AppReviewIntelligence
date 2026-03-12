"""Generic scheduler schema package."""

from app.schemas.scheduler.request import StartScraperSchedulerRequest
from app.schemas.scheduler.response import (
    SchedulerProvidersResponse,
    ScraperSchedulerResponse,
)

__all__ = [
    "StartScraperSchedulerRequest",
    "ScraperSchedulerResponse",
    "SchedulerProvidersResponse",
]
