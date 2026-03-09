"""Exception models for Google Play scraping API responses."""

from pydantic import BaseModel


class ScrapeGoogleAppStoreException(BaseModel):
    """Non-fatal error record produced during search/review steps.

    Attributes:
        stage: Pipeline stage where the error happened (`search` or `reviews`).
        query: Query associated with search failure when available.
        appId: App package id associated with review failure when available.
        error: Original exception string from the scraper call.
    """

    stage: str
    query: str | None = None
    appId: str | None = None
    error: str
