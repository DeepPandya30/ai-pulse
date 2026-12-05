"""Ingestion: fetch -> validate -> normalize -> AI-relevance gate -> dedupe -> identify type -> store -> log.

Registry-style sources (model registries, GitHub/Hugging Face trending) are handled by tracker modules that
maintain their own tables and only emit articles for genuinely new, notable records.
"""

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.logging import log
from app.models import Article, DuplicateRecord, IngestionLog, ResearchPaper, Source
from app.services.ai.heuristic import is_ai_relevant
from app.services.ingestion.content_type import detect_content_type, is_primary
from app.services.ingestion.fetchers import FetchError, FetchResult, RawItem, fetch_source
from app.services.ingestion.normalize import canonicalize_url, content_fingerprint, normalize_title, strip_html

logger = logging.getLogger(__name__)

MAX_TITLE = 500
MAX_TEXT = 20_000


@dataclass
class IngestResult:
    log_id: int
    new_article_ids: list[int]
    status: str


def validate_item(item: RawItem) -> str | None:
    """Returns a rejection reason, or None if the item is acceptable."""
    if not item.title or len(item.title.strip()) < 5:
        return "title too short"
    parts = urlsplit(item.url or "")
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return "invalid url"
    return None


async def _find_duplicate(
    session: AsyncSession, source_id: int, item: RawItem, canonical: str, fingerprint: str, title_norm: str
) -> tuple[Article | None, str | None]:
    """Returns (existing article, reason) if this item is already stored."""
    existing = (await session.execute(select(Article).where(Article.canonical_url == canonical))).scalar_one_or_none()
    if existing:
        return existing, "canonical_url"
    if item.external_id:
        existing = (
            await session.execute(
                select(Article).where(Article.source_id == source_id, Article.external_id == item.external_id[:1024])
            )
        ).scalar_one_or_none()
        if existing:
            return existing, "source_id"
    recent = datetime.now(UTC) - timedelta(days=7)
    existing = (
        await session.execute(
            select(Article).where(Article.content_hash == fingerprint, Article.fetched_at >= recent).limit(1)
        )
    ).scalar_one_or_none()
    if existing:
        return existing, "content_hash"
    # Identical normalized headline within 48h is syndicated copy (e.g. wire stories), not a new report.
    if len(title_norm.split()) >= 6:
        window = datetime.now(UTC) - timedelta(hours=48)
        existing = (
            await session.execute(
                select(Article).where(Article.title_normalized == title_norm, Article.fetched_at >= window).limit(1)
            )
        ).scalar_one_or_none()
        if existing:
            return existing, "title"
    return None, None


def apply_source_rules(source: Source, items: list[RawItem]) -> tuple[list[RawItem], int]:
    """Admin-configurable per-source rules: `skip_title_regex` drops items (e.g. nightlies, alphas);
    `title_prefix` names bare release titles ("v2.1.3" -> "Claude Code v2.1.3"). Returns (kept, skipped)."""
    cfg = source.config or {}
    skip = re.compile(cfg["skip_title_regex"], re.I) if cfg.get("skip_title_regex") else None
    prefix = cfg.get("title_prefix")
    kept = []
    for item in items:
        if skip and skip.search(item.title or ""):
            continue
        if prefix and not (item.title or "").lower().startswith(prefix.lower()):
            item.title = f"{prefix} {item.title}"
        kept.append(item)
    return kept, len(items) - len(kept)


async def store_items(session: AsyncSession, source: Source, items: list[RawItem], log_row: IngestionLog) -> list[int]:
    now = datetime.now(UTC)
    items, skipped = apply_source_rules(source, items)
    log_row.filtered_count = (log_row.filtered_count or 0) + skipped
    new_ids: list[int] = []
    seen_in_batch: set[str] = set()
    # Items already past retention would be deleted by the next cleanup and re-fetched forever.
    too_old = now - timedelta(days=settings.RETENTION_DAYS) if settings.RETENTION_DAYS > 0 else None
    for item in items[: settings.INGEST_MAX_ITEMS_PER_SOURCE]:
        if validate_item(item):
            log_row.invalid_count += 1
            continue
        if too_old and item.published_at and item.published_at < too_old:
            log_row.filtered_count += 1
            continue
        canonical = canonicalize_url(item.url)
        if canonical in seen_in_batch:
            continue
        seen_in_batch.add(canonical)
        title = strip_html(item.title)[:MAX_TITLE]
        title_norm = normalize_title(title)
        body = (item.content or item.description or "")[:MAX_TEXT]
        if source.ai_filter and not is_ai_relevant(title, body[:2000]):
            log_row.filtered_count += 1
            continue
        fingerprint = content_fingerprint(title, body)

        existing, reason = await _find_duplicate(session, source.id, item, canonical, fingerprint, title_norm)
        if existing:
            log_row.duplicate_count += 1
            # The same item seen elsewhere may carry a newer engagement signal (e.g. paper upvotes on HF).
            if item.engagement and (existing.engagement or 0) < item.engagement:
                existing.engagement = item.engagement
                existing.extra = {**(existing.extra or {}), **{k: v for k, v in item.extra.items() if v}}
                if existing.content_type == "paper":
                    await session.execute(
                        ResearchPaper.__table__.update()
                        .where(ResearchPaper.article_id == existing.id)
                        .values(upvotes=item.engagement)
                    )
            # Re-seeing our own feed item is expected; only cross-source duplicates are worth reviewing.
            if existing.source_id != source.id:
                session.add(
                    DuplicateRecord(
                        existing_article_id=existing.id,
                        source_id=source.id,
                        incoming_url=item.url[:2048],
                        incoming_title=title,
                        reason=reason,
                    )
                )
            continue

        content_type = detect_content_type(source, item)
        published = item.published_at
        estimated = published is None
        if published is None or published > now + timedelta(hours=1):
            published, estimated = now, True

        stmt = (
            insert(Article)
            .values(
                source_id=source.id,
                external_id=(item.external_id or "")[:1024] or None,
                title=title,
                title_normalized=title_norm,
                original_url=item.url[:2048],
                canonical_url=canonical[:2048],
                author=(item.author or "")[:500] or None,
                description=(item.description or "")[:MAX_TEXT] or None,
                extracted_content=(item.content or "")[:MAX_TEXT] or None,
                image_url=(item.image_url or "")[:2048] or None,
                published_at=published,
                published_at_estimated=estimated,
                language=(item.language or source.language or "en")[:8],
                content_hash=fingerprint,
                content_type=content_type,
                is_primary_source=is_primary(source, content_type),
                engagement=item.engagement,
                extra=item.extra or {},
            )
            .on_conflict_do_nothing(index_elements=["canonical_url"])
            .returning(Article.id)
        )
        new_id = (await session.execute(stmt)).scalar_one_or_none()
        if new_id is None:
            log_row.duplicate_count += 1
            continue
        new_ids.append(new_id)
        log_row.new_count += 1
        if content_type == "paper" and item.extra.get("arxiv_id"):
            await _store_paper(session, new_id, item, title, published)
    return new_ids


async def _store_paper(session: AsyncSession, article_id: int, item: RawItem, title: str, published: datetime) -> None:
    x = item.extra
    await session.execute(
        insert(ResearchPaper)
        .values(
            article_id=article_id,
            arxiv_id=x["arxiv_id"],
            title=title,
            authors=x.get("authors") or [],
            abstract=item.description or "",
            primary_category=x.get("primary_category") or (x.get("categories") or [None])[0],
            categories=x.get("categories") or [],
            paper_url=x.get("hf_url") or item.url,
            pdf_url=x.get("pdf_url"),
            code_url=x.get("code_url"),
            published_at=published,
            upvotes=item.engagement or 0,
        )
        .on_conflict_do_nothing(index_elements=["arxiv_id"])
    )


TRACKER_TYPES = ("openrouter", "hf_models", "hf_trending", "github_search")


async def _run_tracker(session: AsyncSession, source: Source, log_row: IngestionLog) -> list[int]:
    from app.services.trackers import run_tracker

    return await run_tracker(session, source, log_row)


def _persist_fetch_state(source: Source, result: FetchResult) -> None:
    """Remember conditional-GET validators and provider state so unchanged feeds aren't reprocessed."""
    config = dict(source.config or {})
    if result.etag:
        config["etag"] = result.etag
    if result.last_modified:
        config["last_modified"] = result.last_modified
    if result.state:
        config["state"] = result.state
    if config != (source.config or {}):
        source.config = config


async def ingest_source(session: AsyncSession, source: Source, *, items: list[RawItem] | None = None) -> IngestResult:
    """Fetch one source and store new articles. `items` may be injected (tests, webhooks)."""
    source_id = source.id
    log_row = IngestionLog(
        source_id=source_id, status="running", fetched_count=0, new_count=0, duplicate_count=0, invalid_count=0, filtered_count=0
    )
    session.add(log_row)
    await session.flush()
    new_ids: list[int] = []
    try:
        if source.source_type in TRACKER_TYPES and items is None:
            new_ids = await _run_tracker(session, source, log_row)
        else:
            result: FetchResult | None = None
            if items is None:
                result = await asyncio.to_thread(
                    fetch_source, source.source_type, source.feed_url, source.config or {}, source.language
                )
                items = result.items
            log_row.fetched_count = len(items)
            log_row.not_modified = bool(result and result.not_modified)
            new_ids = await store_items(session, source, items, log_row)
            if result is not None:
                _persist_fetch_state(source, result)
        log_row.status = "success"
        source.last_status, source.last_error = "success", None
    except FetchError as exc:
        log_row.status, log_row.error = "failed", str(exc)[:2000]
        source.last_status, source.last_error = "failed", str(exc)[:2000]
        log(logger, logging.WARNING, "ingestion failed", source_id=source.id, error=str(exc))
    except Exception as exc:  # noqa: BLE001 - one bad source must not stop the pipeline
        await session.rollback()
        error = f"{type(exc).__name__}: {exc}"[:2000]
        log_row = IngestionLog(source_id=source_id, status="failed", error=error)
        session.add(log_row)
        source = await session.get(Source, source_id)
        source.last_status, source.last_error = "failed", error
        new_ids = []
        logger.exception("unexpected ingestion error for source %s", source_id)
    now = datetime.now(UTC)
    log_row.finished_at = now
    source.last_fetched_at = now
    await session.commit()
    log(logger, logging.INFO, "ingestion finished", source_id=source.id, status=log_row.status, new=len(new_ids))
    return IngestResult(log_id=log_row.id, new_article_ids=new_ids, status=log_row.status)
