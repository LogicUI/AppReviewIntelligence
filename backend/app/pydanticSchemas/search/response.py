"""Search response schemas."""

from pydantic import BaseModel, Field
from pydantic import UUID4
from datetime import datetime


class SearchResult(BaseModel):
    """Single search result from semantic search.

    Attributes
    ----------
    id: UUID4
        Unique identifier for the scraped text record
    source_type: str
        Source platform (e.g., "reddit", "playstore", "appstore")
    source_name: str
        Name of the source app/platform
    product_name: str | None
        Name of the product being reviewed
    title: str | None
        Title of the review or content
    raw_text: str
        Full text content of the review
    summary: str | None
        AI-generated summary of the content
    topics: list[str] | None
        List of topics extracted from the content
    sentiment_label: str | None
        Sentiment classification (e.g., "positive", "negative", "mixed")
    score: float
        Relevance score (similarity for vector search, rank for full-text)
    occurred_at: datetime | None
        When the review/content was originally created
    """

    id: UUID4 = Field(..., description="Unique identifier")
    source_type: str = Field(..., description="Source platform")
    source_name: str = Field(..., description="Source name")
    product_name: str | None = Field(None, description="Product name")
    title: str | None = Field(None, description="Review title")
    raw_text: str = Field(..., description="Full text content")
    summary: str | None = Field(None, description="AI-generated summary")
    topics: list[str] | None = Field(None, description="Extracted topics")
    sentiment_label: str | None = Field(None, description="Sentiment classification")
    score: float = Field(..., description="Relevance score")
    occurred_at: datetime | None = Field(None, description="When the content was created")


class SearchResponse(BaseModel):
    """Response model for semantic search.

    Attributes
    ----------
    results: list[SearchResult]
        List of search results sorted by relevance
    total: int
        Total number of results returned
    query: str
        The original search query
    search_type: str
        Type of search performed ("vector" or "fulltext")
    """

    results: list[SearchResult] = Field(..., description="Search results")
    total: int = Field(..., description="Total number of results")
    query: str = Field(..., description="Original search query")
    search_type: str = Field(..., description="Search type performed")
