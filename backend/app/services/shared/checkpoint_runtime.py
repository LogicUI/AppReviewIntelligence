"""Generic checkpoint and raw-record persistence runtime for scrapers."""

from __future__ import annotations

from datetime import UTC, datetime
import json
from typing import Any, Callable, Generic, TypeVar

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.dataClasses.shared import CheckpointModuleApi, CheckpointProviderConfig
from app.services.shared.logger import get_logger
from app.services.shared.quality_filter_service import evaluate_review_quality

logger = get_logger(__name__)

CheckpointRespT = TypeVar("CheckpointRespT")


class CheckpointRuntime(Generic[CheckpointRespT]):
    """Shared checkpoint/state/raw-record runtime for scraper providers."""

    def __init__(
        self,
        *,
        checkpoint_key: str,
        state_backend: str,
        default_scan_terms: list[str],
        checkpoint_model: Any,
        raw_model: Any,
        session_factory: Callable[[], Any],
        build_default_state: Callable[[], dict[str, Any]],
        build_checkpoint_summary: Callable[[dict[str, Any]], dict[str, Any]],
        load_file_state: Callable[[], dict[str, Any]],
        save_file_state: Callable[[dict[str, Any]], None],
        reset_file_state: Callable[[], dict[str, Any]],
        checkpoint_response_factory: Callable[[dict[str, Any]], CheckpointRespT],
        source_type_default: str,
        helpful_votes_extractor: Callable[[dict[str, Any]], int | None],
        include_app_review_tokens: bool,
        parse_reviewed_at_strings: bool,
    ) -> None:
        """Initialize checkpoint runtime.

        Args:
            checkpoint_key: Unique checkpoint identifier.
            state_backend: Active backend (`file` or `postgres`).
            default_scan_terms: Default terms for state migration fallback.
            checkpoint_model: SQLAlchemy checkpoint model class.
            raw_model: SQLAlchemy raw-review model class.
            session_factory: Callable returning SQLAlchemy session factory.
            build_default_state: Builds provider default checkpoint state.
            build_checkpoint_summary: Builds API summary from checkpoint state.
            load_file_state: File backend load implementation.
            save_file_state: File backend save implementation.
            reset_file_state: File backend reset implementation.
            checkpoint_response_factory: Builds provider checkpoint response model.
            source_type_default: Default source type stored in raw records.
            helpful_votes_extractor: Payload helper-vote parser callback.
            include_app_review_tokens: Whether migration adds app review tokens.
            parse_reviewed_at_strings: Whether ISO datetime strings are parsed.
        """

        self._checkpoint_key = checkpoint_key
        self._state_backend = state_backend
        self._default_scan_terms = default_scan_terms
        self._checkpoint_model = checkpoint_model
        self._raw_model = raw_model
        self._session_factory = session_factory
        self._build_default_state = build_default_state
        self._build_checkpoint_summary = build_checkpoint_summary
        self._load_file_state = load_file_state
        self._save_file_state = save_file_state
        self._reset_file_state = reset_file_state
        self._checkpoint_response_factory = checkpoint_response_factory
        self._source_type_default = source_type_default
        self._helpful_votes_extractor = helpful_votes_extractor
        self._include_app_review_tokens = include_app_review_tokens
        self._parse_reviewed_at_strings = parse_reviewed_at_strings

    @classmethod
    def from_provider_config(
        cls,
        config: CheckpointProviderConfig[CheckpointRespT],
    ) -> CheckpointRuntime[CheckpointRespT]:
        """Build runtime from provider configuration adapter."""

        def _extract_helpful_votes(payload: dict[str, Any]) -> int | None:
            for key in config.helpful_vote_keys:
                raw_value = payload.get(key)
                if raw_value is None:
                    continue
                try:
                    return int(raw_value)
                except (TypeError, ValueError):
                    continue
            return None

        return cls(
            checkpoint_key=config.checkpoint_key,
            state_backend=config.state_backend,
            default_scan_terms=config.default_scan_terms,
            checkpoint_model=config.checkpoint_model,
            raw_model=config.raw_model,
            session_factory=config.session_factory,
            build_default_state=config.build_default_state,
            build_checkpoint_summary=config.build_checkpoint_summary,
            load_file_state=config.load_file_state,
            save_file_state=config.save_file_state,
            reset_file_state=config.reset_file_state,
            checkpoint_response_factory=config.checkpoint_response_factory,
            source_type_default=config.source_type_default,
            helpful_votes_extractor=_extract_helpful_votes,
            include_app_review_tokens=config.include_app_review_tokens,
            parse_reviewed_at_strings=config.parse_reviewed_at_strings,
        )

    def _migrate_checkpoint_state(self, state: dict[str, Any]) -> dict[str, Any]:
        """Normalize legacy checkpoint keys and ensure required defaults."""

        if "scan_terms" not in state and "seed_queries" in state:
            state["scan_terms"] = state["seed_queries"]
        if "scan_index" not in state and "query_index" in state:
            state["scan_index"] = state["query_index"]
        state.pop("seed_queries", None)
        state.pop("query_index", None)
        state.setdefault("scan_terms", self._default_scan_terms)
        state.setdefault("scan_index", 0)
        state.setdefault("seen_app_ids", [])
        state.setdefault("seen_review_ids", [])
        if self._include_app_review_tokens:
            state.setdefault("app_review_tokens", {})
        state.setdefault("app_review_pages", {})
        state.setdefault("completed_apps", [])
        state.setdefault("last_run_at", None)
        return state

    def load_checkpoint(self, default_state: dict[str, Any]) -> dict[str, Any]:
        """Load checkpoint row from database or create one with defaults."""

        logger.debug("Loading checkpoint from database", checkpoint_key=self._checkpoint_key)

        session_local = self._session_factory()
        with session_local() as session:
            row = session.get(self._checkpoint_model, self._checkpoint_key)
            if row is None:
                logger.info("Checkpoint not found, creating with defaults", checkpoint_key=self._checkpoint_key)
                row = self._checkpoint_model(
                    checkpoint_key=self._checkpoint_key,
                    state=default_state,
                )
                session.add(row)
                session.commit()
                return default_state
            logger.debug("Checkpoint loaded successfully", checkpoint_key=self._checkpoint_key)
            return dict(row.state)

    def save_checkpoint(self, state: dict[str, Any]) -> None:
        """Persist checkpoint row to database using upsert semantics."""

        logger.debug("Saving checkpoint to database", checkpoint_key=self._checkpoint_key)

        session_local = self._session_factory()
        with session_local() as session:
            stmt = insert(self._checkpoint_model).values(
                checkpoint_key=self._checkpoint_key,
                state=state,
                updated_at=func.now(),
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=[self._checkpoint_model.checkpoint_key],
                set_={"state": state, "updated_at": func.now()},
            )
            session.execute(stmt)
            session.commit()
            logger.debug("Checkpoint saved successfully", checkpoint_key=self._checkpoint_key)

    def reset_checkpoint(self, default_state: dict[str, Any]) -> dict[str, Any]:
        """Replace checkpoint row with default state and return saved payload."""

        logger.info("Resetting checkpoint to defaults", checkpoint_key=self._checkpoint_key)
        self.save_checkpoint(default_state)
        return default_state

    def append_raw_reviews(self, records: list[dict[str, Any]]) -> int:
        """Insert raw records into provider table and return inserted count."""

        if not records:
            logger.debug("No records to append, skipping")
            return 0

        logger.info("Appending raw reviews to database", record_count=len(records))

        session_local = self._session_factory()
        inserted = 0
        duplicates = 0
        errors = 0

        def _normalize_reviewed_at(value: Any) -> datetime | None:
            if isinstance(value, datetime):
                return value.astimezone(UTC)
            if self._parse_reviewed_at_strings and isinstance(value, str) and value.strip():
                try:
                    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(
                        UTC
                    )
                except ValueError:
                    return None
            return None

        def _safe_json_payload(value: Any) -> dict[str, Any]:
            payload = value if isinstance(value, dict) else {}
            return json.loads(json.dumps(payload, default=str))

        try:
            with session_local() as session:
                for rec in records:
                    try:
                        reviewed_at = _normalize_reviewed_at(rec.get("reviewed_at"))
                        payload = _safe_json_payload(rec.get("review_payload", {}))
                        if "quality_pass" in rec:
                            quality_score = int(rec.get("quality_score") or 0)
                            quality_pass = bool(rec.get("quality_pass"))
                            quality_reasons = list(rec.get("quality_reasons") or [])
                            quality_version = str(rec.get("quality_version") or "v1")
                        else:
                            quality = evaluate_review_quality(
                                raw_text=str(rec.get("raw_text", "")),
                                thumbs_up_count=self._helpful_votes_extractor(payload),
                            )
                            quality_score = quality.score
                            quality_pass = quality.passed
                            quality_reasons = quality.reasons
                            quality_version = quality.version

                        stmt = insert(self._raw_model).values(
                            review_id=rec["review_id"],
                            app_id=rec["app_id"],
                            app_name=rec.get("app_name"),
                            scan_term=rec.get("scan_term"),
                            source_type=rec.get("source_type", self._source_type_default),
                            source_name=rec.get("source_name"),
                            url=rec.get("url"),
                            title=rec.get("title"),
                            raw_text=rec.get("raw_text", ""),
                            rating=rec.get("rating"),
                            reviewed_at=reviewed_at,
                            review_payload=payload,
                            quality_score=quality_score,
                            quality_pass=quality_pass,
                            quality_reasons=quality_reasons,
                            quality_version=quality_version,
                        )
                        stmt = stmt.on_conflict_do_nothing(index_elements=[self._raw_model.review_id])
                        result = session.execute(stmt)
                        row_count = int(result.rowcount or 0)
                        if row_count > 0:
                            inserted += row_count
                        else:
                            duplicates += 1
                    except Exception as exc:
                        errors += 1
                        logger.error(
                            "Failed to insert raw review record",
                            review_id=rec.get("review_id"),
                            app_id=rec.get("app_id"),
                            error_type=type(exc).__name__,
                            error_message=str(exc),
                            exc_info=True,
                        )

                session.commit()

            logger.info(
                "Raw reviews append completed",
                total_records=len(records),
                inserted=inserted,
                duplicates=duplicates,
                errors=errors,
            )

        except Exception as exc:
            logger.error(
                "Failed to append raw reviews batch",
                record_count=len(records),
                error_type=type(exc).__name__,
                error_message=str(exc),
                exc_info=True,
            )
            raise

        return inserted

    def pending_raw_count(self) -> int:
        """Return number of pending enrichment rows in raw table."""

        logger.debug("Querying pending raw reviews count")

        session_local = self._session_factory()
        with session_local() as session:
            stmt = select(func.count()).select_from(self._raw_model).where(
                self._raw_model.enrichment_status == "pending"
            )
            count = int(session.scalar(stmt) or 0)
            logger.debug("Pending raw reviews count queried", count=count)
            return count

    def load_state(self) -> dict[str, Any]:
        """Load active state from configured backend and normalize it."""

        logger.debug("Loading state", backend=self._state_backend)

        if self._state_backend == "postgres":
            state = self._migrate_checkpoint_state(
                self.load_checkpoint(self._build_default_state())
            )
            logger.debug("State loaded from postgres", backend=self._state_backend)
            return state

        state = self._load_file_state()
        logger.debug("State loaded from file", backend=self._state_backend)
        return state

    def save_state(self, state: dict[str, Any]) -> None:
        """Persist active state to the configured backend."""

        logger.debug("Saving state", backend=self._state_backend)

        if self._state_backend == "postgres":
            self.save_checkpoint(state)
            return

        self._save_file_state(state)
        logger.debug("State saved to file", backend=self._state_backend)

    def reset_state(self) -> dict[str, Any]:
        """Reset active state in configured backend and return reset payload."""

        logger.info("Resetting state to defaults", backend=self._state_backend)

        default_state = self._build_default_state()
        if self._state_backend == "postgres":
            return self.reset_checkpoint(default_state)

        state = self._reset_file_state()
        logger.info("State reset to file defaults", backend=self._state_backend)
        return state

    def append_raw_records(self, records: list[dict[str, Any]]) -> int:
        """Persist records only when state backend supports DB raw tables."""

        if self._state_backend != "postgres":
            return 0
        return self.append_raw_reviews(records)

    def get_checkpoint(self) -> CheckpointRespT:
        """Build provider checkpoint response from current state summary."""

        return self._checkpoint_response_factory(
            self._build_checkpoint_summary(self.load_state())
        )

    def reset_checkpoint_summary(self) -> CheckpointRespT:
        """Reset state and return provider checkpoint summary response."""

        state = self.reset_state()
        return self._checkpoint_response_factory(self._build_checkpoint_summary(state))

    def module_api(self) -> CheckpointModuleApi[CheckpointRespT]:
        """Build provider-facing checkpoint API callables."""

        return CheckpointModuleApi(
            load_checkpoint=self.load_checkpoint,
            save_checkpoint=self.save_checkpoint,
            reset_checkpoint=self.reset_checkpoint,
            append_raw_reviews=self.append_raw_reviews,
            pending_raw_count=self.pending_raw_count,
            load_state=self.load_state,
            save_state=self.save_state,
            reset_state=self.reset_state,
            append_raw_records=self.append_raw_records,
            get_checkpoint=self.get_checkpoint,
            reset_checkpoint_summary=self.reset_checkpoint_summary,
        )

    def bind_module_api(self, namespace: dict[str, object]) -> None:
        """Bind checkpoint API callables into a module namespace."""

        api = self.module_api()
        namespace["load_checkpoint"] = api.load_checkpoint
        namespace["save_checkpoint"] = api.save_checkpoint
        namespace["reset_checkpoint"] = api.reset_checkpoint
        namespace["append_raw_reviews"] = api.append_raw_reviews
        namespace["pending_raw_count"] = api.pending_raw_count
        namespace["load_state"] = api.load_state
        namespace["save_state"] = api.save_state
        namespace["reset_state"] = api.reset_state
        namespace["append_raw_records"] = api.append_raw_records
        namespace["get_checkpoint"] = api.get_checkpoint
        namespace["reset_checkpoint_summary"] = api.reset_checkpoint_summary
