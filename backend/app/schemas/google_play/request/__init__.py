"""Request schemas for Google Play API."""

from app.schemas.google_play.request.google_play_scheduler_request import StartGooglePlaySchedulerRequest
from app.schemas.google_play.request.scrape_google_app_store_request import ScrapeGoogleAppStoreRequest

__all__ = ["ScrapeGoogleAppStoreRequest", "StartGooglePlaySchedulerRequest"]
