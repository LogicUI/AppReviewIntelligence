"""Semantic search API routes for vector and full-text search."""

from contextlib import contextmanager
from typing import Generator

from fastapi import APIRouter
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session

from app.pydanticSchemas.search.request import SearchRequest
from app.pydanticSchemas.search.response import SearchResponse, SearchResult
from app.services.search_service import SearchService


router = APIRouter(prefix="/v1", tags=["search"])


def get_search_dsn() -> str:
    """Get PostgreSQL DSN for search from environment.

    Returns:
        str: PostgreSQL connection string with psycopg driver
    """
    import os

    dsn = os.getenv("SUPABASE_DSN")
    if not dsn:
        # Fallback to localhost Supabase
        dsn = "postgresql://postgres:postgres@localhost:54322/appintelligence"

    # Convert to SQLAlchemy format
    if dsn.startswith("postgresql://"):
        dsn = dsn.replace("postgresql://", "postgresql+psycopg://", 1)
    return dsn


@contextmanager
def get_db_session() -> Generator[Session, None, None]:
    """Create and manage database session for search requests.

    Yields:
        Session: SQLAlchemy database session

    Example:
        >>> with get_db_session() as db:
        ...     search_service = SearchService(db)
        ...     results = search_service.search("app crashes")
    """
    engine = create_engine(get_search_dsn(), pool_pre_ping=True, future=True)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False, future=True)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


@router.get("/search-health")
async def health() -> dict[str, str]:
    """Return service heartbeat for search API.

    Returns:
        dict[str, str]: Status marker and database connection status
    """
    try:
        with get_db_session() as db:
            # Test connection
            db.execute("SELECT 1")
        return {"status": "ok", "database": "connected"}
    except Exception as e:
        return {"status": "error", "database": f"disconnected: {str(e)}"}


@router.get("/reviews", response_model=SearchResponse)
async def get_reviews(limit: int = 100) -> SearchResponse:
    """Get recent reviews for initial page load, balanced across all sources.

    Args:
        limit: Maximum number of reviews to return (default: 100)

    Returns:
        SearchResponse: Recent reviews with balanced representation from all sources
    """
    with get_db_session() as db:
        # Calculate how many reviews to fetch from each source (divide evenly)
        per_source = max(1, limit // 3)

        # Fetch balanced reviews from each source type
        reviews_by_source = {}
        sources = ["appstore", "reddit", "playstore"]

        for source in sources:
            query = text("""
                SELECT id, source_type, source_name, product_name, title,
                       raw_text, summary, topics, sentiment_label,
                       ts_rank(search_vector, plainto_tsquery('english', 'app')) as score
                FROM scraped_text
                WHERE source_type = :source
                  AND search_vector IS NOT NULL
                ORDER BY created_at DESC NULLS LAST, score DESC
                LIMIT :limit
            """)

            results = db.execute(query, {"source": source, "limit": per_source})
            reviews_by_source[source] = []
            for row in results:
                reviews_by_source[source].append({
                    "id": row[0],
                    "source_type": row[1],
                    "source_name": row[2],
                    "product_name": row[3],
                    "title": row[4],
                    "raw_text": row[5],
                    "summary": row[6],
                    "topics": row[7],
                    "sentiment_label": row[8],
                    "score": float(row[9]) if row[9] else 0.0,
                    "occurred_at": None,
                })

        # Interleave results from all three sources
        all_results = []
        max_length = max(len(reviews_by_source[s]) for s in sources)

        for i in range(max_length):
            for source in sources:
                if i < len(reviews_by_source[source]):
                    all_results.append(reviews_by_source[source][i])

        # Convert dict results to SearchResult models
        search_results = [
            SearchResult(
                id=r["id"],
                source_type=r["source_type"],
                source_name=r["source_name"],
                product_name=r["product_name"],
                title=r["title"],
                raw_text=r["raw_text"],
                summary=r["summary"],
                topics=r["topics"],
                sentiment_label=r["sentiment_label"],
                score=r["score"],
                occurred_at=r["occurred_at"],
            )
            for r in all_results[:limit]  # Limit final results
        ]

        return SearchResponse(
            results=search_results,
            total=len(search_results),
            query="recent",
            search_type="fulltext",
        )


@router.post("/search", response_model=SearchResponse)
async def search(req: SearchRequest) -> SearchResponse:
    """Perform semantic search across reviews and scraped text.

    Supports two search modes:
    - **Vector search** (default): Uses AI embeddings for semantic understanding.
      Finds conceptually similar content even without exact keyword matches.
    - **Full-text search**: Uses traditional keyword matching with ranking.
      Faster but less semantically aware.

    Vector search is recommended for:
    - Conceptual queries ("app sync issues", "poor customer support")
    - Finding related content without exact keywords
    - Better semantic matching

    Full-text search is useful for:
    - Exact keyword matches
    - Faster results on large datasets
    - Traditional search behavior

    Args:
        req: Search request with query, filters, and options

    Returns:
        SearchResponse: Search results with relevance scores, metadata,
        and search type performed

    Examples:
        >>> # Vector semantic search for "app crashes"
        >>> search(SearchRequest(query="app crashes", limit=5))

        >>> # Full-text search with sentiment filter
        >>> search(SearchRequest(
        ...     query="subscription pricing",
        ...     filter_sentiment="negative",
        ...     use_vector_search=False,
        ...     limit=10
        ... ))

        >>> # High-precision vector search
        >>> search(SearchRequest(
        ...     query="data loss",
        ...     match_threshold=0.8,
        ...     limit=20
        ... ))
    """
    with get_db_session() as db:
        search_service = SearchService(db)
        results, search_type = search_service.search(
            query=req.query,
            limit=req.limit,
            filter_sentiment=req.filter_sentiment,
            use_vector_search=req.use_vector_search,
            match_threshold=req.match_threshold,
        )

        # Convert dict results to SearchResult models
        search_results = [
            SearchResult(
                id=r["id"],
                source_type=r["source_type"],
                source_name=r["source_name"],
                product_name=r.get("product_name"),
                title=r.get("title"),
                raw_text=r["raw_text"],
                summary=r.get("summary"),
                topics=r.get("topics"),
                sentiment_label=r.get("sentiment_label"),
                score=r["score"],
                occurred_at=r.get("occurred_at"),
            )
            for r in results
        ]

        return SearchResponse(
            results=search_results,
            total=len(search_results),
            query=req.query,
            search_type=search_type,
        )
