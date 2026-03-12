"""Search request schemas."""

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    """Request model for semantic search across reviews and scraped text.

    Attributes
    ----------
    query: str
        The search query text
    filter_sentiment: str | None
        Optional sentiment filter (e.g., "positive", "negative", "mixed")
    limit: int
        Maximum number of results to return (default: 10, max: 100)
    use_vector_search: bool
        Whether to use vector embedding search (true) or full-text search (false)
        Default is True for better semantic matching
    match_threshold: float
        Similarity threshold for vector search (0.0 to 1.0). Only used when use_vector_search=True
        Default is 0.7
    """

    query: str = Field(..., min_length=1, description="Search query text")
    filter_sentiment: str | None = Field(
        None, description="Optional sentiment filter (e.g., 'positive', 'negative', 'mixed')"
    )
    limit: int = Field(10, ge=1, le=500, description="Maximum number of results")
    use_vector_search: bool = Field(
        True, description="Use vector embedding search (true) or full-text search (false)"
    )
    match_threshold: float = Field(
        0.7, ge=0.0, le=1.0, description="Similarity threshold for vector search"
    )
