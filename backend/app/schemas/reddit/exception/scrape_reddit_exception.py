"""Exception models for Reddit scraping API responses."""

from pydantic import BaseModel


class ScrapeRedditException(BaseModel):
    """Non-fatal error record produced during subreddit/post fetching steps.

    Attributes:
        stage: Pipeline stage where the error happened (`search` or `posts`).
        query: Query associated with search failure when available.
        appId: Subreddit name associated with post failure when available.
        error: Original exception string from the scraper call.
    """

    stage: str
    query: str | None = None
    appId: str | None = None
    error: str
