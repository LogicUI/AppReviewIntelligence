"""Semantic search service using vector embeddings and full-text search."""

import logging
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session


logger = logging.getLogger(__name__)


SearchType = Literal["vector", "fulltext"]


class SearchService:
    """Service for performing semantic search across reviews and scraped text.

    Uses Supabase PostgreSQL functions:
    - search_reviews_by_embedding: Vector semantic search with cosine similarity
    - search_reviews_simple: Full-text search with ts_rank
    """

    def __init__(self, db: Session) -> None:
        """Initialize search service with database session.

        Args:
            db: SQLAlchemy session
        """
        self.db = db

    def search(
        self,
        query: str,
        limit: int = 10,
        filter_sentiment: str | None = None,
        use_vector_search: bool = True,
        match_threshold: float = 0.7,
    ) -> tuple[list[dict], SearchType]:
        """Perform semantic search across scraped text and reviews.

        Args:
            query: Search query text
            limit: Maximum number of results (default: 10)
            filter_sentiment: Optional sentiment filter (e.g., "positive", "negative")
            use_vector_search: If True, use vector embeddings; otherwise use full-text
              Note: Vector search requires embeddings to be set up. Falls back to full-text if unavailable.
            match_threshold: Minimum similarity score for vector search (0.0-1.0)

        Returns:
            Tuple of (results list, search type used)
        """
        # For now, always use full-text search
        # Vector search requires proper embedding generation service
        return self._fulltext_search(query, limit, filter_sentiment), "fulltext"

    def _vector_search(
        self,
        query: str,
        limit: int,
        filter_sentiment: str | None,
        match_threshold: float,
    ) -> list[dict]:
        """Perform vector embedding search using cosine similarity.

        Uses the PostgreSQL search_reviews_by_embedding_fixed function which:
        1. Finds a proxy embedding using full-text search
        2. Finds similar content using cosine distance operator (<=>)
        3. Returns results with similarity scores

        Args:
            query: Search query text
            limit: Maximum number of results
            filter_sentiment: Optional sentiment filter
            match_threshold: Minimum similarity threshold

        Returns:
            List of search results with metadata
        """
        try:
            # Use the fixed vector search function with explicit casts
            func_call = """
                SELECT * FROM public.search_reviews_by_embedding_fixed(
                    CAST(:query AS TEXT),
                    CAST(:threshold AS FLOAT),
                    CAST(:limit AS INT),
                    CAST(:sentiment AS TEXT)
                )
            """

            results = self.db.execute(
                text(func_call),
                {
                    "query": query,
                    "threshold": match_threshold,
                    "limit": limit,
                    "sentiment": filter_sentiment,
                },
            )

            rows = results.fetchall()
            logger.info(f"Vector search returned {len(rows)} results for query: {query}")

            return [self._format_vector_result(row) for row in rows]

        except Exception as e:
            logger.error(f"Vector search failed: {e}")
            # Fallback to full-text search
            logger.info("Falling back to full-text search")
            return self._fulltext_search(query, limit, filter_sentiment)

    def _fulltext_search(
        self,
        query: str,
        limit: int,
        filter_sentiment: str | None,
    ) -> list[dict]:
        """Perform full-text search using PostgreSQL tsvector.

        Uses the search_reviews_simple function which:
        1. Converts query to tsquery using plainto_tsquery
        2. Matches against pre-computed search_vector column
        3. Ranks results using ts_rank
        4. Balances and interleaves results across all three sources

        Args:
            query: Search query text
            limit: Maximum number of results
            filter_sentiment: Optional sentiment filter

        Returns:
            List of search results with relevance scores
        """
        try:
            # Calculate how many reviews to fetch from each source (divide evenly)
            per_source = max(1, limit // 3)

            # Fetch balanced reviews from each source type
            reviews_by_source = {}
            sources = ["appstore", "reddit", "playstore"]

            for source in sources:
                # Build query with sentiment filter if provided
                sentiment_filter = ""
                params = {
                    "source": source,
                    "query": query,
                    "limit": per_source
                }

                if filter_sentiment:
                    sentiment_filter = "AND sentiment_label ILIKE :sentiment"
                    params["sentiment"] = f"%{filter_sentiment}%"

                sql = f"""
                    SELECT id, source_type, source_name, product_name, title,
                           raw_text, summary, topics, sentiment_label,
                           ts_rank(search_vector, plainto_tsquery('english', :query)) as score
                    FROM scraped_text
                    WHERE source_type = :source
                      AND search_vector @@ plainto_tsquery('english', :query)
                      {sentiment_filter}
                    ORDER BY score DESC
                    LIMIT :limit
                """

                results = self.db.execute(text(sql), params)
                reviews_by_source[source] = [self._format_fulltext_result(row) for row in results]

            # Interleave results from all three sources
            all_results = []
            max_length = max(len(reviews_by_source[s]) for s in sources)

            for i in range(max_length):
                for source in sources:
                    if i < len(reviews_by_source[source]):
                        all_results.append(reviews_by_source[source][i])

            logger.info(f"Full-text search returned {len(all_results)} balanced results for query: {query}")

            return all_results[:limit]

        except Exception as e:
            logger.error(f"Full-text search failed: {e}")
            return []

    def _format_vector_result(self, row: tuple) -> dict:
        """Format vector search result row into dictionary.

        Args:
            row: Tuple from search_reviews_by_embedding function

        Returns:
            Formatted result dictionary
        """
        # The function returns: id, source_type, source_name, product_name,
        # title, raw_text, summary, topics, sentiment_label, similarity
        return {
            "id": row[0],
            "source_type": row[1],
            "source_name": row[2],
            "product_name": row[3],
            "title": row[4],
            "raw_text": row[5],
            "summary": row[6],
            "topics": row[7],
            "sentiment_label": row[8],
            "score": float(row[9]),  # similarity score
            "occurred_at": None,  # Would need additional query if needed
        }

    def _format_fulltext_result(self, row: tuple) -> dict:
        """Format full-text search result row into dictionary.

        Args:
            row: Tuple from search_reviews_simple function

        Returns:
            Formatted result dictionary
        """
        # The function returns: id, source_type, source_name, product_name,
        # title, raw_text, summary, topics, sentiment_label, rank
        return {
            "id": row[0],
            "source_type": row[1],
            "source_name": row[2],
            "product_name": row[3],
            "title": row[4],
            "raw_text": row[5],
            "summary": row[6],
            "topics": row[7],
            "sentiment_label": row[8],
            "score": float(row[9]),  # ts_rank score
            "occurred_at": None,
        }
